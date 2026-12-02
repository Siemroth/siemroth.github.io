from otree.api import *
import json
import random
import secrets
import time
from pathlib import Path
from wtforms import Form, BooleanField, StringField
from wtforms.fields.html5 import IntegerField
from wtforms.validators import AnyOf, InputRequired, NumberRange
from .domain import (balanced_assignments, accuracy_sequence, draw_reliability, question_ids, money,
                     belief_bonus, remaining_pools, validate_config, remap_question,
                     draw_tournament_competitors, tournament_assignments,
                     MATCHED_TOURNAMENT_POLICY, NO_AI_PILOT)
from .lifecycle import excluded, arrive, withdraw, payment_status, report

BANK_DATA = json.loads(Path(__file__).with_name('questions.json').read_text(encoding='utf-8'))
BANK = {q['id']: q for q in BANK_DATA['questions']}
PROTOCOL_VERSION = '2026-10-20'
CONSENT_VERSION = '2026-10-20-v1'

class C(BaseConstants):
    NAME_IN_URL = 'labgpt'
    PLAYERS_PER_GROUP = None
    NUM_ROUNDS = 25

class Subsession(BaseSubsession):
    pass

class Group(BaseGroup):
    pass

class Player(BasePlayer):
    condition = models.StringField()
    environment = models.StringField()
    question_id = models.StringField()
    block_order = models.StringField()
    ai_sequence = models.StringField()
    ai_available = models.BooleanField(initial=False)
    ai_correct = models.BooleanField(initial=False)
    opened_at = models.FloatField(initial=0)
    deadline = models.FloatField(initial=0)
    revealed_at = models.FloatField(initial=0)
    ai_at = models.FloatField(initial=0)
    ai_action = models.StringField(initial='')
    ai_answer = models.StringField(initial='')
    selected_answer = models.StringField(initial='')
    answer = models.StringField(choices=['A', 'B', 'C', 'D'], blank=True)
    ended_at = models.FloatField(initial=0)
    timed_out = models.BooleanField(initial=False)
    correct = models.BooleanField(initial=False)
    display_started_at = models.FloatField(initial=0)
    display_completed_at = models.FloatField(initial=0)
    failure_rate = models.IntegerField(min=0, max=100, label='Estimated LabGPT failure rate (%)')
    block_correct_estimate = models.IntegerField(min=0, max=15, label='Number of the 15 questions LabGPT answered correctly (0–15)')
    estimate_with_ai = models.IntegerField(min=0, max=15, label='How many of the 15 questions with LabGPT available did you answer correctly?')
    estimate_without_ai = models.IntegerField(min=0, max=25, label='How many questions without LabGPT available did you answer correctly?')
    relative_confidence = models.IntegerField(min=0, max=100, label='What percentage of other participants do you think you outperformed? (0–100)')
    competition_enjoy = models.IntegerField(min=1, max=7, label='I enjoy competing against other people.')
    competition_motivate = models.IntegerField(min=1, max=7, label='Competition motivates me to perform better.')
    competition_avoid = models.IntegerField(min=1, max=7, label='I prefer to avoid competitive situations.')
    stress = models.IntegerField(min=0, max=10, label='How much stress did you experience during the experiment? (0 = none; 10 = extreme)')
    age = models.IntegerField(min=18, max=120, blank=True, label='Age in years (optional)')
    gender = models.StringField(choices=['Woman', 'Man', 'Non-binary', 'Self-describe', 'Prefer not to say'], label='Gender')
    gender_description = models.StringField(blank=True, label='How do you describe your gender? (optional)')
    education = models.StringField(choices=['Secondary or below', 'Further education', 'Undergraduate degree / studying', 'Postgraduate degree / studying', 'PhD / studying', 'Other', 'Prefer not to say'], label='Education')
    study_field = models.StringField(blank=True, label='Field of study or work (optional)')
    ai_frequency = models.StringField(choices=['Never', 'Less than monthly', 'Monthly', 'Weekly', 'Daily', 'Prefer not to say'], label='How often do you use AI chatbots or LLMs such as ChatGPT, Claude, Copilot, or Gemini?')
    pool_choice = models.StringField(choices=[['random', 'No charge: draw from all remaining questions'], ['self', 'Pay to draw from my self-answered questions'], ['ai', 'Pay to draw from my AI-answered questions']], initial='random')
    first_two = models.StringField(initial='')
    third_round = models.IntegerField(initial=0)
    total_correct = models.IntegerField(initial=0)
    tournament_rank = models.IntegerField(initial=0)
    tournament_winner = models.BooleanField(initial=False)
    task_payment = models.CurrencyField(initial=0)
    third_payment = models.CurrencyField(initial=0)
    belief_payment = models.CurrencyField(initial=0)
    ai_charges = models.CurrencyField(initial=0)
    pool_charge = models.CurrencyField(initial=0)
    belief_category = models.StringField(initial='')
    payment_finalized = models.BooleanField(initial=False)

class Event(ExtraModel):
    player = models.Link(Player)
    timestamp = models.FloatField()
    kind = models.StringField()
    payload = models.LongStringField()

def event(player, kind, payload=None):
    Event.create(player=player, timestamp=time.time(), kind=kind, payload=json.dumps(payload or {}, ensure_ascii=False))

def creating_session(subsession):
    config = subsession.session.config
    players = subsession.get_players()
    if subsession.round_number == 1:
        validate_config(config, len(players))
        subsession.session.vars['protocol_version'] = PROTOCOL_VERSION
        tournament = config['environment'] == 'tournament'
        if tournament:
            subsession.session.vars['tournament_policy'] = MATCHED_TOURNAMENT_POLICY
        seed = secrets.randbits(128)
        rng = random.Random(seed)
        participant_ids = [p.participant.id_in_session for p in players]
        if config['name'] == NO_AI_PILOT:
            conditions = ['no_ai'] * len(players)
        elif tournament:
            conditions = tournament_assignments(len(players), rng)
        else:
            conditions = balanced_assignments(len(players), rng)
        tie_order = participant_ids.copy()
        rng.shuffle(tie_order)
        subsession.session.vars['allocation_seed'] = str(seed)
        subsession.session.vars['tie_order'] = tie_order
        subsession.session.vars['question_bank_sha256'] = BANK_DATA['source_sha256']
        competitors = draw_tournament_competitors(dict(zip(participant_ids, conditions)), rng) if tournament else {}
        for p, condition in zip(players, conditions):
            blocks = rng.sample(['block1', 'block2', 'block3'], 3)
            reliability = draw_reliability(condition, rng)
            seq = accuracy_sequence(condition, reliability)
            questions = question_ids(blocks)
            option_orders = {qid: rng.sample(list('ABCD'), 4) for qid in questions}
            design = dict(condition=condition, reliability=reliability, blocks=blocks, sequence=seq,
                          questions=questions, option_orders=option_orders)
            if tournament:
                design['tournament_competitor_ids'] = competitors[p.participant.id_in_session]
            p.participant.vars['design'] = design
    for p in players:
        design = p.participant.vars['design']
        p.condition = design['condition']
        p.environment = config['environment']
        p.block_order = json.dumps(design['blocks'])
        p.ai_sequence = json.dumps(design['sequence'])
        p.question_id = design['questions'][p.round_number - 1]
        p.ai_available = p.condition != 'no_ai' and 6 <= p.round_number <= 20
        if p.ai_available:
            p.ai_correct = design['sequence'][p.round_number - 6]

def common(player, page):
    visits = player.participant.vars.get('page_visits', {})
    key = f'{player.round_number}:{page}'
    if key not in visits:
        visits[key] = time.time()
        player.participant.vars['page_visits'] = visits
        event(player, 'page_open', dict(page=page))
    cfg = player.session.config
    values = {k: f'£{money(cfg[k]):.2f}' for k in ('reward', 'ai_cost', 'pool_cost', 'endowment', 'belief_max', 'participation_fee')}
    values.update(has_ai=player.condition != 'no_ai', pressure=player.environment == 'time_pressure',
                  tournament=player.environment == 'tournament', seconds=cfg['question_seconds'],
                  double_reward=f'£{2 * money(cfg["reward"]):.2f}')
    return values

def open_question(player):
    if not player.opened_at:
        player.opened_at = time.time()
        event(player, 'question_open')
    if player.environment == 'time_pressure' and not player.deadline and not player.ended_at:
        player.deadline = player.opened_at + player.session.config['question_seconds']
        event(player, 'clock_start', dict(trigger='question_open', deadline=player.deadline))

def option_order(player):
    # Preserve the original order for sessions created before randomization.
    return player.participant.vars['design'].get('option_orders', {}).get(player.question_id, list('ABCD'))

def question_for(player):
    return remap_question(BANK[player.question_id], option_order(player))

def response_for(player):
    return question_for(player)['ai']['correct' if player.ai_correct else 'incorrect']

def public_state(player):
    state = dict(type='state', revealed=bool(player.revealed_at), action=player.ai_action,
                 selected=player.selected_answer, deadline=player.deadline,
                 remaining=max(0, player.deadline - time.time()) if player.deadline else None,
                 elapsed=max(0, time.time() - player.opened_at),
                 expired=bool(player.deadline and time.time() >= player.deadline),
                 display_completed=bool(player.display_completed_at))
    if player.revealed_at:
        q = question_for(player)
        state['question'] = dict(prompt=q['prompt'], options=q['options'])
    if player.ai_action == 'ask':
        response = response_for(player)
        state['response'] = dict(answer=response['answer'], explanation=response['explanation'])
    if player.ai_action == 'delegate':
        state['submit'] = True
    return state

class ConsentForm(Form):
    """Store consent in participant metadata, without changing the database schema."""
    consent_confirmed = BooleanField()
    consent_action = StringField(validators=[InputRequired(), AnyOf(['accept', 'decline'])])
    non_field_error = None

    def validate(self):
        valid = super().validate()
        if self.consent_action.data == 'accept' and not self.consent_confirmed.data:
            self.consent_confirmed.errors.append('Please tick the consent box before continuing.')
            return False
        return valid

    def populate_obj(self, player):
        player.participant.vars['consent'] = dict(
            accepted=self.consent_action.data == 'accept',
            version=CONSENT_VERSION,
            timestamp=time.time(),
        )


class StudyPage(Page):
    def inner_dispatch(self, request):
        if excluded(self.participant):
            from otree.templating import render
            return render('labgpt/Withdrawn.html', {})
        return super().inner_dispatch(request)


class Consent(StudyPage):
    form_model = 'player'
    form_fields = ['consent_confirmed', 'consent_action']

    def get_form(self, instance, formdata=None):
        return ConsentForm(formdata=formdata)

    @staticmethod
    def is_displayed(player):
        return player.round_number == 1

    @staticmethod
    def vars_for_template(player):
        return common(player, 'consent')

    @staticmethod
    def before_next_page(player, timeout_happened):
        event(player, 'consent_decision', player.participant.vars['consent'])
        if player.environment == 'tournament' and excluded(player.participant):
            withdraw(player.session, player.participant.code, 'Declined initial consent', actor='participant')


class ConsentDeclined(Page):
    @staticmethod
    def is_displayed(player):
        return player.round_number == 1 and not player.participant.vars.get('consent', {}).get('accepted', False)

    @staticmethod
    def error_message(player, values):
        return 'You have not consented to participate. You may close this window.'


class SeatNumberForm(Form):
    seat_number = IntegerField(
        'Please enter your seat number (displayed next to your monitor), so we can pay you the right amount at the end.',
        validators=[InputRequired(), NumberRange(min=1, max=32, message='Enter a whole number from 1 to 32.')],
        render_kw=dict(min=1, max=32, step=1),
    )
    non_field_error = None

    def populate_obj(self, player):
        seat_number = self.seat_number.data
        player.participant.vars['seat_number'] = seat_number
        player.participant.set_label(str(seat_number))


class SeatNumber(StudyPage):
    form_model = 'player'
    form_fields = ['seat_number']

    def get_form(self, instance, formdata=None):
        return SeatNumberForm(formdata=formdata)

    @staticmethod
    def is_displayed(player):
        return player.round_number == 1

    @staticmethod
    def vars_for_template(player):
        return common(player, 'seat_number')

    @staticmethod
    def before_next_page(player, timeout_happened):
        event(player, 'page_submit', dict(page='seat_number', seat_number=player.participant.vars['seat_number']))


class Instructions(StudyPage):
    @staticmethod
    def is_displayed(player):
        return player.round_number == 1

    @staticmethod
    def vars_for_template(player):
        return common(player, 'instructions')

    @staticmethod
    def before_next_page(player, timeout_happened):
        event(player, 'page_submit', dict(page='instructions'))

class Question(StudyPage):
    form_model = 'player'
    form_fields = ['answer']
    timer_text = 'Time remaining:'
    preserve_unsubmitted_inputs = False

    @staticmethod
    def vars_for_template(player):
        open_question(player)
        values = common(player, 'question')
        n = player.round_number
        phase = 'Before the main task' if n <= 5 else ('After the main task' if n > 20 else f'Main block {(n - 6) // 5 + 1} of 3')
        values.update(round_number=n, phase=phase, ai_available=player.ai_available, progress=round((n - 1) / 25 * 100))
        return values

    @staticmethod
    def get_timeout_seconds(player):
        open_question(player)
        return max(0, player.deadline - time.time()) if player.deadline else None

    @staticmethod
    def live_method(player, data):
        if excluded(player.participant):
            return {player.id_in_group: dict(type='state', withdrawn=True)}
        open_question(player)
        if not isinstance(data, dict):
            return
        kind = data.get('type', 'restore')
        allowed = {'restore', 'reveal', 'select', 'ask', 'delegate', 'display_started', 'display_completed'}
        if kind not in allowed:
            return
        expired = bool(player.deadline and time.time() >= player.deadline)
        if not player.ended_at and not expired:
            if kind == 'reveal' and not player.revealed_at and player.ai_action != 'delegate':
                player.revealed_at = time.time()
                event(player, 'reveal')
            elif kind == 'select' and player.ai_action != 'delegate':
                answer = data.get('answer')
                if answer in ('A', 'B', 'C', 'D') and answer != player.selected_answer:
                    player.selected_answer = answer
                    event(player, 'answer_change', dict(answer=answer))
            elif kind in ('ask', 'delegate') and player.ai_available and not player.ai_action:
                player.ai_action = kind
                player.ai_at = time.time()
                player.ai_answer = response_for(player)['answer']
                if kind == 'delegate':
                    player.selected_answer = player.ai_answer
                event(player, kind, dict(answer=player.ai_answer,
                                         fee_if_selected=str(money(player.session.config['ai_cost']))))
            elif kind in ('display_started', 'display_completed') and player.ai_action == 'ask':
                field = kind + '_at'
                if not getattr(player, field):
                    setattr(player, field, time.time())
                    event(player, kind, dict(reduced_motion=bool(data.get('reduced_motion'))))
        state = public_state(player)
        state['request_id'] = data.get('request_id')
        return {player.id_in_group: state}

    @staticmethod
    def error_message(player, values):
        if player.ended_at or player.ai_action == 'delegate' or (player.deadline and time.time() >= player.deadline):
            return
        if not values.get('answer'):
            return 'Choose an answer before continuing.'

    @staticmethod
    def before_next_page(player, timeout_happened):
        if player.ended_at:
            return
        player.timed_out = bool(timeout_happened or (player.deadline and time.time() >= player.deadline))
        if player.ai_action == 'delegate':
            player.answer = player.ai_answer
        elif player.timed_out:
            player.answer = player.selected_answer
        if player.answer != player.selected_answer:
            event(player, 'answer_change', dict(answer=player.answer, source='form'))
            player.selected_answer = player.answer
        player.correct = player.answer == question_for(player)['correct']
        player.ended_at = time.time()
        event(player, 'submit', dict(answer=player.answer, timed_out=player.timed_out))

class BlockBelief(StudyPage):
    form_model = 'player'

    @staticmethod
    def is_displayed(player):
        return player.round_number in (5, 10, 15, 20, 25)

    @staticmethod
    def get_form_fields(player):
        return ['block_correct_estimate'] if player.condition != 'no_ai' and player.round_number == 20 else []

    @staticmethod
    def vars_for_template(player):
        values = common(player, 'block_belief')
        values.update(
            ai_next_block=player.condition != 'no_ai' and player.round_number in (5, 10, 15),
            collect_ai_belief=bool(BlockBelief.get_form_fields(player)),
            task_complete=player.round_number == 25,
        )
        return values

    @staticmethod
    def before_next_page(player, timeout_happened):
        payload = dict(page='block_belief')
        if BlockBelief.get_form_fields(player):
            payload['block_correct_estimate'] = player.block_correct_estimate
        event(player, 'page_submit', payload)

class FinalBeliefs(StudyPage):
    form_model = 'player'

    @staticmethod
    def is_displayed(player):
        return player.round_number == 25

    @staticmethod
    def get_form_fields(player):
        return (['estimate_with_ai'] if player.condition != 'no_ai' else []) + ['estimate_without_ai']

    @staticmethod
    def vars_for_template(player):
        values = common(player, 'final_beliefs')
        values['without_count'] = 25 if player.condition == 'no_ai' else 10
        return values

    @staticmethod
    def error_message(player, values):
        n = 25 if player.condition == 'no_ai' else 10
        if values['estimate_without_ai'] > n:
            return f'Your estimate for questions without AI must be between 0 and {n}.'

    @staticmethod
    def before_next_page(player, timeout_happened):
        event(player, 'page_submit', dict(page='final_beliefs'))

class Questionnaire(StudyPage):
    form_model = 'player'
    form_fields = ['relative_confidence', 'competition_enjoy', 'competition_motivate', 'competition_avoid', 'stress', 'age', 'gender', 'gender_description', 'education', 'study_field', 'ai_frequency']

    @staticmethod
    def is_displayed(player):
        return player.round_number == 25

    @staticmethod
    def vars_for_template(player):
        return common(player, 'questionnaire')

    @staticmethod
    def before_next_page(player, timeout_happened):
        event(player, 'page_submit', dict(page='questionnaire'))
        prepare_draw(player)

def get_pools(player):
    return remaining_pools([dict(round=p.round_number, ai_used=bool(p.ai_action)) for p in player.in_all_rounds()], json.loads(player.first_two))

def prepare_draw(player):
    if not player.first_two:
        player.first_two = json.dumps(random.SystemRandom().sample(list(range(1, 26)), 2))
        event(player, 'first_two_draw', dict(rounds=json.loads(player.first_two)))

class PoolChoice(StudyPage):
    form_model = 'player'
    form_fields = ['pool_choice']

    @staticmethod
    def is_displayed(player):
        if player.round_number != 25 or not player.first_two:
            return False
        pools = get_pools(player)
        return bool(pools['self'] and pools['ai'])

    @staticmethod
    def vars_for_template(player):
        values = common(player, 'pool_choice')
        pools = get_pools(player)
        values.update(self_count=len(pools['self']), ai_count=len(pools['ai']))
        return values

    @staticmethod
    def error_message(player, values):
        pools = get_pools(player)
        if values['pool_choice'] != 'random' and not (pools['self'] and pools['ai']):
            return 'A paid choice is available only when both pools contain questions.'

    @staticmethod
    def before_next_page(player, timeout_happened):
        event(player, 'page_submit', dict(page='pool_choice', choice=player.pool_choice))

def finalize(player):
    if excluded(player.participant):
        return
    if player.payment_finalized:
        return
    if player.environment == 'tournament' and not player.tournament_rank:
        raise ValueError('Tournament payments require a finalized ranking.')
    prepare_draw(player)
    config = player.session.config
    rounds = player.in_all_rounds()
    player.total_correct = sum(p.correct for p in rounds)
    pools = get_pools(player)
    paid_choice = player.pool_choice != 'random' and bool(pools['self'] and pools['ai'])
    candidates = pools[player.pool_choice] if paid_choice else pools['self'] + pools['ai']
    player.third_round = secrets.choice(candidates)
    first_correct = sum(rounds[n - 1].correct for n in json.loads(player.first_two))
    multiplier = (2 if player.tournament_winner else 0) if player.environment == 'tournament' else 1
    player.task_payment = cu(money(config['reward']) * multiplier * first_correct)
    player.third_payment = cu(money(config['reward']) * rounds[player.third_round - 1].correct)
    selected = json.loads(player.first_two) + [player.third_round]
    player.ai_charges = cu(money(config['ai_cost']) * sum(bool(rounds[n - 1].ai_action) for n in selected))
    player.pool_charge = cu(money(config['pool_cost']) if paid_choice else 0)
    player.belief_category = secrets.choice(['with_ai', 'without_ai']) if player.condition != 'no_ai' else 'without_ai'
    subset = [p for p in rounds if p.ai_available == (player.belief_category == 'with_ai')]
    estimate = getattr(player, 'estimate_' + player.belief_category)
    player.belief_payment = cu(belief_bonus(estimate, sum(p.correct for p in subset), len(subset), config['belief_max']))
    player.payoff = cu(config['endowment']) + player.task_payment + player.third_payment + player.belief_payment - player.ai_charges - player.pool_charge
    player.payment_finalized = True
    event(player, 'payment_finalized', dict(first_two=json.loads(player.first_two), third=player.third_round,
                                          belief_category=player.belief_category, payoff=str(player.payoff)))

class TournamentWait(StudyPage):

    @staticmethod
    def is_displayed(player):
        return player.round_number == 25 and player.environment == 'tournament'

    @staticmethod
    def vars_for_template(player):
        arrive(player)
        return common(player, 'tournament_wait')

    @staticmethod
    def live_method(player, data):
        if not excluded(player.participant):
            arrive(player)
        return {player.id_in_group: dict(withdrawn=excluded(player.participant), ready=player.payment_finalized)}

    @staticmethod
    def error_message(player, values):
        if not player.payment_finalized:
            return 'Waiting for the remaining active participants to finish.'

class Results(StudyPage):
    @staticmethod
    def is_displayed(player):
        return player.round_number == 25

    @staticmethod
    def vars_for_template(player):
        finalize(player)
        values = common(player, 'results')
        rounds = player.in_all_rounds()
        selected = json.loads(player.first_two) + [player.third_round]
        values.update(total=player.participant.payoff_plus_participation_fee(),
                      selected=[dict(number=n, correct=rounds[n-1].correct) for n in selected],
                      belief_label='with LabGPT available' if player.belief_category == 'with_ai' else 'without LabGPT available',
                      self_total=sum(p.correct for p in rounds if not p.ai_available),
                      ai_total=sum(p.correct for p in rounds if p.ai_available))
        return values

page_sequence = [SeatNumber, Instructions, Question, BlockBelief, FinalBeliefs, Questionnaire, PoolChoice, TournamentWait, Results]

def custom_export(players):
    yield ['record_type', 'session', 'participant', 'round', 'environment', 'condition', 'question_id', 'timestamp', 'event', 'data_json']
    fields = ['block_order', 'ai_sequence', 'ai_available', 'ai_correct', 'opened_at', 'deadline', 'revealed_at', 'ai_at', 'ai_action', 'ai_answer', 'selected_answer', 'answer', 'ended_at', 'timed_out', 'correct', 'display_started_at', 'display_completed_at', 'failure_rate', 'block_correct_estimate']
    payment_fields = ['first_two', 'third_round', 'pool_choice', 'total_correct', 'tournament_rank', 'tournament_winner', 'task_payment', 'third_payment', 'belief_payment', 'ai_charges', 'pool_charge', 'belief_category', 'payment_finalized', 'payoff', 'estimate_with_ai', 'estimate_without_ai'] + Questionnaire.form_fields
    for p in players:
        prefix = [p.session.code, p.participant.code, p.round_number, p.environment, p.condition, p.question_id]
        data = {key: p.field_maybe_none(key) for key in fields}
        data['ai_reliability'] = p.participant.vars['design'].get('reliability')
        data['session_treatment'] = p.session.config['name']
        data['protocol_version'] = p.session.vars.get('protocol_version', 'legacy')
        data['withdrawal'] = p.participant.vars.get('withdrawal')
        if p.round_number == 1:
            data['consent'] = p.participant.vars.get('consent')
        data['correct_answer'] = question_for(p)['correct']
        data['option_order'] = option_order(p)
        data['source_correct_answer'] = BANK[p.question_id]['correct']
        yield ['trial', *prefix, p.ended_at, '', json.dumps(data, default=str)]
        for e in Event.filter(player=p):
            yield ['event', *prefix, e.timestamp, e.kind, e.payload]
        if p.round_number == 25:
            data = {key: p.field_maybe_none(key) for key in payment_fields}
            data.update(allocation_seed=p.session.vars['allocation_seed'], tie_order=p.session.vars['tie_order'],
                        config=p.session.config, source_sha256=BANK_DATA['source_sha256'],
                        protocol_version=p.session.vars.get('protocol_version', 'legacy'))
            data['consent'] = p.participant.vars.get('consent')
            data['withdrawal'] = p.participant.vars.get('withdrawal')
            data['seat_number'] = p.participant.vars.get('seat_number')
            data['participant_id_in_session'] = p.participant.id_in_session
            data['payment_status'] = payment_status(p)
            data['total_payment'] = str(p.participant.payoff_plus_participation_fee()) if p.payment_finalized and not excluded(p.participant) else None
            data['tournament_policy'] = p.session.vars.get('tournament_policy')
            if p.environment == 'tournament':
                data['tournament_competitor_ids'] = p.participant.vars['design'].get('tournament_competitor_ids')
            data['tournament_finalization'] = p.session.vars.get('tournament_finalization')
            yield ['payment', *prefix, '', '', json.dumps(data, default=str)]


def vars_for_admin_report(subsession):
    return dict(withdrawal_report=report(subsession.session))


# oTree provides a report renderer but no user-defined report POST hook.
# Keep the small authenticated adapter in project code, not in site-packages.
from .admin import install_admin_actions
install_admin_actions()
