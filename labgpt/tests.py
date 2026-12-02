from otree.api import Bot, Submission, SubmissionMustFail
from . import *
from otree.database import db
from types import SimpleNamespace
from unittest.mock import patch
from itertools import product


def check_payment_selection(config):
    """Exercise the actual finalizer with fixed draws, without changing study data."""
    rounds = [SimpleNamespace(round_number=n, correct=False, ai_available=6 <= n <= 20,
                              ai_action={6: 'ask', 7: 'delegate', 8: 'ask', 9: 'ask'}.get(n, ''))
              for n in range(1, 26)]
    for environment, correct in product(('normal', 'time_pressure', 'tournament'), (False, True)):
        for r in rounds:
            r.correct = correct
        for first, third, expected_count in (([1, 2], 3, 0), ([1, 2], 6, 1), ([6, 1], 7, 2), ([6, 7], 8, 3)):
            p = SimpleNamespace(
                participant=SimpleNamespace(vars={}), tournament_rank=1,
                payment_finalized=False, first_two=json.dumps(first), pool_choice='random',
                session=SimpleNamespace(config=config), condition='good_start',
                environment=environment, tournament_winner=False,
                estimate_with_ai=0, estimate_without_ai=0, in_all_rounds=lambda: rounds,
            )
            with patch('labgpt.event') as recorded, patch('labgpt.secrets.choice', side_effect=[third, 'with_ai']) as draw:
                finalize(p)
                assert p.ai_charges == cu(expected_count * money(config['ai_cost']))
                assert p.task_payment == cu(2 * money(config['reward']) * correct * (environment != 'tournament'))
                assert p.third_payment == cu(money(config['reward']) * correct)
                assert p.payoff == cu(config['endowment']) + p.task_payment + p.third_payment + p.belief_payment - p.ai_charges
                saved = (p.payoff, p.third_round, p.ai_charges)
                finalize(p)
                assert saved == (p.payoff, p.third_round, p.ai_charges)
                assert draw.call_count == 2 and recorded.call_count == 1

class PlayerBot(Bot):
    def play_round(self):
        # Browser requests use a separate ORM session; reload page-open timestamps.
        db.expire_all()
        p = self.player
        if p.round_number == 1:
            if p.id_in_group == 1:
                check_payment_selection(p.session.config)
            assert not p.opened_at and not p.deadline
            if p.session.config['name'] == NO_AI_PILOT:
                assert all(other.condition == 'no_ai' for other in p.subsession.get_players())
            if p.id_in_group == 1:
                for invalid in ('', '0', '33', '1.5', 'abc'):
                    yield SubmissionMustFail(SeatNumber, dict(seat_number=invalid), check_html=False)
            seat_number = 32 if p.id_in_group == 2 else (p.id_in_group - 1) % 32 + 1
            yield SeatNumber, dict(seat_number=seat_number)
            db.expire_all()
            p = self.player
            assert p.participant.vars['seat_number'] == seat_number
            assert p.participant.label == str(seat_number)
            yield Instructions
            db.expire_all()
            p = self.player
        original_design = dict(p.participant.vars['design'])
        if p.condition != 'no_ai':
            sequence = original_design['sequence']
            reliability = original_design['reliability']
            assert sequence == accuracy_sequence(p.condition, reliability)
            assert all(sum(sequence[i:i + 5]) == reliability // 20 for i in (0, 5, 10))
            prefix_length = 1 if reliability == 80 else 2
            assert sequence[:prefix_length] == [p.condition == 'good_start'] * prefix_length
        else:
            assert original_design['reliability'] is None and original_design['sequence'] == []
        initial = Question.live_method(p, {'type': 'restore'})[p.id_in_group]
        assert 'question' not in initial and 'response' not in initial
        assert 'correct' not in initial and 'ai_correct' not in initial
        deadline = p.deadline
        assert bool(deadline) == (p.environment == 'time_pressure')
        if deadline:
            assert deadline == p.opened_at + p.session.config['question_seconds']
        db.commit()
        clock_events = Event.filter(player=p, kind='clock_start')
        assert len(clock_events) == int(p.environment == 'time_pressure'), (p.round_number, len(clock_events))
        if clock_events:
            assert json.loads(clock_events[0].payload)['trigger'] == 'question_open'
        Question.live_method(p, {'type': 'restore'})
        assert p.deadline == deadline
        if p.environment == 'time_pressure' and p.round_number in (1, 2):
            if p.round_number == 2:
                Question.live_method(p, {'type': 'select', 'answer': 'B'})
                assert p.deadline == deadline
            # Neither timeout requires revealing the question or using AI.
            assert p.deadline > time.time()
            p.deadline = time.time() - 1
            Question.live_method(p, {'type': 'select', 'answer': 'D'})
            assert p.selected_answer == ('B' if p.round_number == 2 else '')
            db.commit()
            yield Submission(Question, dict(answer='D'), timeout_happened=True, check_html=False)
            db.expire_all()
            p = self.player
            assert p.timed_out
            assert p.answer == ('B' if p.round_number == 2 else '')
        elif p.round_number in (3, 11, 21):
            result = Question.live_method(p, {'type': 'select', 'answer': 'D'})[p.id_in_group]
            assert result['selected'] == 'D' and 'question' not in result
            restored = Question.live_method(p, {'type': 'restore'})[p.id_in_group]
            assert restored['selected'] == 'D' and not restored['revealed']
            assert p.deadline == deadline
            db.commit()
            yield Submission(Question, dict(answer='D'), check_html=False)
            db.expire_all()
            p = self.player
            assert p.answer == 'D' and not p.revealed_at
            assert p.correct == (question_for(p)['correct'] == 'D')
        elif p.ai_available and p.round_number == 7:
            Question.live_method(p, {'type': 'delegate'})
            assert not p.revealed_at
            assert p.deadline == deadline
            ai_at = p.ai_at
            Question.live_method(p, {'type': 'ask'})
            Question.live_method(p, {'type': 'delegate'})
            assert p.ai_action == 'delegate' and p.ai_at == ai_at
            db.commit()
            yield Submission(Question, dict(answer=''), check_html=False)
            p = self.player
            assert p.answer == p.ai_answer
        else:
            yield SubmissionMustFail(Question, dict(answer=''), check_html=False)
            p = self.player
            if p.ai_available and p.round_number in (6, 8):
                result = Question.live_method(p, {'type': 'ask'})[p.id_in_group]
                clock_deadline = p.deadline
                assert bool(clock_deadline) == (p.environment == 'time_pressure')
                assert set(result['response']) == {'answer', 'explanation'}
                ai_at = p.ai_at
                Question.live_method(p, {'type': 'ask'})
                Question.live_method(p, {'type': 'delegate'})
                assert p.ai_action == 'ask' and p.ai_at == ai_at
                Question.live_method(p, {'type': 'display_started'})
                Question.live_method(p, {'type': 'display_completed'})
                Question.live_method(p, {'type': 'reveal'})
                assert p.deadline == clock_deadline
            elif not p.ai_available:
                Question.live_method(p, {'type': 'ask'})
                assert not p.ai_action
                assert p.deadline == deadline
            Question.live_method(p, {'type': 'reveal'})
            saved_deadline = p.deadline
            Question.live_method(p, {'type': 'reveal'})
            Question.live_method(p, {'type': 'restore'})
            assert p.deadline == saved_deadline
            answer = question_for(p)['correct'] if p.id_in_group % 2 else 'A'
            Question.live_method(p, {'type': 'select', 'answer': answer})
            during_animation = p.environment == 'time_pressure' and p.round_number == 8 and p.ai_available
            if during_animation:
                p.display_completed_at = 0
                p.deadline = time.time() - 1
            db.commit()
            yield Submission(Question, dict(answer=answer), timeout_happened=during_animation, check_html=False)
            p = self.player
        assert p.participant.vars['design'] == original_design
        db.expire_all()
        p = self.player
        assert p.ended_at > 0, (p.id, p.round_number, self.participant_bot.path, p.revealed_at, p.answer)
        ended = p.ended_at
        Question.live_method(p, {'type': 'select', 'answer': 'D'})
        assert p.ended_at == ended
        if BlockBelief.is_displayed(p):
            assert p.round_number in (5, 10, 15, 20, 25)
            if p.condition != 'no_ai' and p.round_number == 20:
                for invalid in (-1, 16, '2.5', ''):
                    yield SubmissionMustFail(BlockBelief, dict(block_correct_estimate=invalid))
                estimate = 0 if p.condition == 'good_start' else 15
                yield BlockBelief, dict(block_correct_estimate=estimate)
                db.expire_all()
                p = self.player
                assert p.block_correct_estimate == estimate
            else:
                assert BlockBelief.get_form_fields(p) == []
                yield BlockBelief
        if p.round_number == 25:
            beliefs = dict(estimate_without_ai=7 if p.condition != 'no_ai' else 18)
            if p.condition != 'no_ai':
                beliefs['estimate_with_ai'] = 10
            yield FinalBeliefs, beliefs
            p = self.player
            survey = dict(relative_confidence=60, competition_enjoy=4, competition_motivate=5,
                                      competition_avoid=3, stress=4, age=30, gender='Prefer not to say',
                                      gender_description='', education='Prefer not to say', study_field='', ai_frequency='Weekly')
            yield Questionnaire, survey
            db.expire_all()
            p = self.player
            if PoolChoice.is_displayed(p):
                yield PoolChoice, dict(pool_choice='self' if p.id_in_group % 2 else 'ai')
                p = self.player
            if p.environment == 'tournament':
                db.expire_all()
                while not self.player.payment_finalized:
                    yield SubmissionMustFail(TournamentWait, check_html=False)
                    db.expire_all()
                yield Submission(TournamentWait, check_html=False)
            yield Submission(Results, check_html=False)
            db.expire_all()
            p = self.player
            assert p.payment_finalized
            assert [json.loads(e.payload)['rounds'] for e in Event.filter(player=p, kind='first_two_draw')] == [json.loads(p.first_two)]
            assert p.third_round not in json.loads(p.first_two)
            selected = json.loads(p.first_two) + [p.third_round]
            assert p.ai_charges == cu(money(p.session.config['ai_cost']) * sum(bool(p.in_round(n).ai_action) for n in selected))
            previous = (p.payoff, p.third_round, p.belief_category)
            finalize(p)
            assert (p.payoff, p.third_round, p.belief_category) == previous
            assert p.participant.payoff_plus_participation_fee() >= cu(5)
            if p.environment == 'tournament':
                by_id = {other.participant.id_in_session: other for other in p.subsession.get_players()}
                assigned = p.participant.vars['design']['tournament_competitor_ids']
                pid = p.participant.id_in_session
                assert len(assigned) == len(set(assigned)) == 5 and pid not in assigned
                assert all((by_id[peer].condition == 'no_ai') == (p.condition == 'no_ai') for peer in assigned)
                tie_order = p.session.vars['tie_order']
                ranking = sorted([pid, *assigned], key=lambda member: (-by_id[member].total_correct,
                                                                       tie_order.index(member)))
                assert p.tournament_rank == ranking.index(pid) + 1
                assert p.tournament_winner == (p.tournament_rank <= 3)
            assert sum(e.kind in ('ask', 'delegate') for r in p.in_all_rounds() for e in Event.filter(player=r)) == (3 if p.condition != 'no_ai' else 0)
            block_submits = [(r.round_number, json.loads(e.payload)) for r in p.in_all_rounds()
                             for e in Event.filter(player=r, kind='page_submit')
                             if json.loads(e.payload)['page'] == 'block_belief']
            assert [n for n, _ in block_submits] == [5, 10, 15, 20, 25]
            assert [n for n, payload in block_submits if 'block_correct_estimate' in payload] == (
                [] if p.condition == 'no_ai' else [20])
