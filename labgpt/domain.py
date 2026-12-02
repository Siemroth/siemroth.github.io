"""Pure allocation and payment rules, independent of oTree/database state."""
from decimal import Decimal, ROUND_HALF_UP
import re

CONDITIONS = ('no_ai', 'good_start', 'bad_start')
NO_AI_PILOT = 'baseline_no_ai'
TOURNAMENT_COMPETITORS = 5
TOURNAMENT_GROUP_SIZE = TOURNAMENT_COMPETITORS + 1
MIN_TOURNAMENT_PARTICIPANTS = 2 * TOURNAMENT_GROUP_SIZE
MIN_TOURNAMENT_FOR_THIRDS = len(CONDITIONS) * TOURNAMENT_GROUP_SIZE
MATCHED_TOURNAMENT_POLICY = 'same-access-v1'

def remap_question(question, order):
    """Order lists source letters in displayed A-D order; never mutate the bank."""
    if sorted(order) != list('ABCD'):
        raise ValueError('Answer order must be a permutation of ABCD.')
    labels = dict(zip(order, 'ABCD'))
    result = dict(question)
    result['options'] = {display: question['options'][source] for display, source in zip('ABCD', order)}
    result['correct'] = labels[question['correct']]
    result['ai'] = {}
    for variant, response in question['ai'].items():
        explanation = re.sub(
            r'(\b(?:[Oo]ption|answer is)\s+)([A-D])\b|^([A-D])(?= is correct\b)',
            lambda m: (m[1] or '') + labels[m[2] or m[3]], response['explanation'])
        result['ai'][variant] = dict(response, answer=labels[response['answer']], explanation=explanation)
    return result

def balanced_assignments(n, rng):
    assignments = list(CONDITIONS) * (n // 3)
    assignments += rng.sample(list(CONDITIONS), n % 3)
    rng.shuffle(assignments)
    return assignments


def tournament_assignments(n, rng):
    if n >= MIN_TOURNAMENT_FOR_THIRDS:
        return balanced_assignments(n, rng)

    ai_conditions = CONDITIONS[1:]
    pairs, extra = divmod(n - TOURNAMENT_GROUP_SIZE, len(ai_conditions))
    assignments = ['no_ai'] * TOURNAMENT_GROUP_SIZE + list(ai_conditions) * pairs
    if extra:
        assignments.append(rng.choice(ai_conditions))
    rng.shuffle(assignments)
    return assignments


def draw_tournament_competitors(conditions, rng):
    pools = {False: [], True: []}
    for pid, condition in conditions.items():
        pools[condition != 'no_ai'].append(pid)
    return {
        pid: rng.sample([peer for peer in pool if peer != pid], TOURNAMENT_COMPETITORS)
        for pool in pools.values()
        for pid in pool
    }

# Fixed patterns apply to positions, not to question identities. Later blocks are
# shared across starting conditions to limit differences between participants.
# Drawn using scripts/draw_ai_patterns.py --seed 99.
AI_PATTERNS = {
    40: {'good_start': ('11000', '01001', '01001'), 'bad_start': ('00011', '01001', '01001')},
    60: {'good_start': ('11100', '11001', '10110'), 'bad_start': ('00111', '11001', '10110')},
    80: {'good_start': ('10111', '11110', '11011'), 'bad_start': ('01111', '11110', '11011')},
}

def draw_reliability(condition, rng):
    if condition == 'no_ai':
        return None
    if condition not in ('good_start', 'bad_start'):
        raise ValueError('Invalid AI condition.')
    return rng.choice((40, 60, 80))

def accuracy_sequence(condition, reliability):
    if condition == 'no_ai':
        if reliability is not None:
            raise ValueError('No-AI participants have no reliability assignment.')
        return []
    if condition not in ('good_start', 'bad_start') or type(reliability) is not int or reliability not in AI_PATTERNS:
        raise ValueError('Invalid AI condition or reliability.')
    return [bit == '1' for block in AI_PATTERNS[reliability][condition] for bit in block]

def question_ids(block_order):
    return ([f'pre_{i}' for i in range(1, 6)]
            + [f'{block}_{i}' for block in block_order for i in range(1, 6)]
            + [f'post_{i}' for i in range(1, 6)])

def money(value):
    raw = Decimal(value) if isinstance(value, Decimal) else Decimal(str(value))
    return raw.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)

def belief_bonus(estimate, actual, n, maximum):
    error = Decimal(estimate - actual) / Decimal(n)
    return money(Decimal(str(maximum)) * (1 - error * error))

def remaining_pools(rounds, first_two):
    eligible = [r for r in rounds if r['round'] not in first_two]
    return {key: [r['round'] for r in eligible if bool(r['ai_used']) == used]
            for key, used in [('self', False), ('ai', True)]}

def rank_participants(scores, tie_order):
    tie_rank = {pid: i for i, pid in enumerate(tie_order)}
    return sorted(scores, key=lambda pid: (-scores[pid], tie_rank[pid]))

def validate_config(config, n):
    if config['environment'] not in ('normal', 'time_pressure', 'tournament'):
        raise ValueError('Unknown environment.')
    if config['environment'] == 'tournament' and n < MIN_TOURNAMENT_PARTICIPANTS:
        raise ValueError(f'Tournament sessions require at least {MIN_TOURNAMENT_PARTICIPANTS} participants '
                         'to assign five distinct competitors with the same access.')
    if config['question_seconds'] <= 0:
        raise ValueError('question_seconds must be positive.')
    for key in ('reward', 'ai_cost', 'pool_cost', 'endowment', 'belief_max'):
        if money(config[key]) < 0 or money(config[key]) != Decimal(str(config[key])):
            raise ValueError(f'{key} must be nonnegative, with at most two decimal places.')
    if money(config['endowment']) < 3 * money(config['ai_cost']) + money(config['pool_cost']):
        raise ValueError('endowment must cover 3 selected-question AI charges plus the pool-choice charge.')
