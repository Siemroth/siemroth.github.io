"""Tournament membership, withdrawal audit, and atomic payment finalization."""
import time

from otree.database import db
from otree.models import Session

from .domain import MATCHED_TOURNAMENT_POLICY, rank_participants


class WithdrawalError(ValueError):
    pass


def excluded(participant):
    return bool(participant.vars.get('withdrawal')) or participant.vars.get('consent', {}).get('accepted') is False


def final_players(session):
    from . import Subsession, C
    return Subsession.objects_get(session=session, round_number=C.NUM_ROUNDS).get_players()


def lock_session(session):
    # HTTP/live requests are serialized by oTree locally; this also serializes
    # finalization and withdrawals across workers when using PostgreSQL.
    return db.query(Session).filter_by(id=session.id).with_for_update().populate_existing().one()


def locked(session, players=None):
    return bool(session.vars.get('tournament_finalization')) or any(
        p.payment_finalized for p in (players if players is not None else final_players(session)))


def try_finalize(session, already_locked=False):
    from . import event, finalize
    if session.config['environment'] != 'tournament':
        return False
    if not already_locked:
        session = lock_session(session)
    players = final_players(session)
    if locked(session, players):
        return True
    if session.vars.get('tournament_policy') != MATCHED_TOURNAMENT_POLICY:
        raise ValueError('Tournament assignments are missing. Start a new tournament session.')
    active = [p for p in players if not excluded(p.participant)]
    if any(not p.participant.vars.get('tournament_ready_at') for p in active):
        return False
    scores = {p.participant.id_in_session: sum(r.correct for r in p.in_all_rounds()) for p in active}
    ranking = rank_participants(scores, session.vars['tie_order'])
    rank_by_id = {pid: rank for rank, pid in enumerate(ranking, 1)}
    snapshot = dict(
        policy=MATCHED_TOURNAMENT_POLICY, finalized_at=time.time(),
        scores={str(k): v for k, v in scores.items()}, comparisons={},
        included=[p.participant.code for p in active],
        excluded=[dict(code=p.participant.code, id_in_session=p.participant.id_in_session,
                       withdrawal=p.participant.vars.get('withdrawal'), consent=p.participant.vars.get('consent'))
                  for p in players if excluded(p.participant)],
    )
    for p in active:
        pid = p.participant.id_in_session
        assigned = p.participant.vars['design']['tournament_competitor_ids']
        active_competitors = [peer for peer in assigned if peer in scores]
        comparison_ranking = sorted([pid, *active_competitors], key=rank_by_id.__getitem__)
        qualifying_places = (len(comparison_ranking) + 1) // 2
        snapshot['comparisons'][str(pid)] = dict(active_competitor_ids=active_competitors,
                                                 ranking=comparison_ranking,
                                                 qualifying_places=qualifying_places)
        p.tournament_rank = comparison_ranking.index(pid) + 1
        p.tournament_winner = p.tournament_rank <= qualifying_places
        finalize(p)
    snapshot['winner_count'] = sum(p.tournament_winner for p in active)
    session.vars['tournament_finalization'] = snapshot
    if players:
        event(players[0], 'tournament_finalized', snapshot)
    return True


def arrive(player):
    from . import event
    session = lock_session(player.session)
    if excluded(player.participant):
        return
    if not player.participant.vars.get('tournament_ready_at'):
        if not all(r.ended_at for r in player.in_all_rounds()):
            raise ValueError('The participant has not completed all questions.')
        required = ['estimate_without_ai'] + (['estimate_with_ai'] if player.condition != 'no_ai' else [])
        if any(player.field_maybe_none(name) is None for name in required):
            raise ValueError('The participant has not completed the performance estimates.')
        player.participant.vars['tournament_ready_at'] = time.time()
        event(player, 'tournament_ready')
    try_finalize(session, already_locked=True)


def withdraw(session, code, reason, actor='researcher'):
    from . import event
    if session.config['environment'] != 'tournament':
        raise WithdrawalError('Researcher withdrawals are available for tournament sessions.')
    reason = reason.strip()
    if not reason or len(reason) > 500:
        raise WithdrawalError('Enter a withdrawal reason between 1 and 500 characters.')
    session = lock_session(session)
    players = final_players(session)
    player = next((p for p in players if p.participant.code == code), None)
    if player is None:
        raise WithdrawalError('This participant does not belong to this session.')
    if player.participant.vars.get('withdrawal'):
        return  # A repeated request must not create another audit record.
    if locked(session, players):
        raise WithdrawalError('Rankings and payments are finalized. Withdrawals can no longer change this session.')
    record = dict(reason=reason, actor=actor, timestamp=time.time(), payment_status='manual_decision_required')
    player.participant.vars['withdrawal'] = record
    event(player, 'withdrawal', record)
    try_finalize(session, already_locked=True)


def payment_status(player):
    if excluded(player.participant):
        return 'withdrawn — manual payment decision'
    return 'finalized' if player.payment_finalized else 'pending'


def report(session):
    players = final_players(session)
    frozen = locked(session, players)
    active = [p for p in players if not excluded(p.participant)]
    return dict(
        tournament=session.config['environment'] == 'tournament', frozen=frozen,
        active_count=len(active), ready_count=sum(bool(p.participant.vars.get('tournament_ready_at')) for p in active),
        rows=[dict(code=p.participant.code, label=p.participant.label or '', number=p.participant.id_in_session,
                   status=payment_status(p) if excluded(p.participant) or p.payment_finalized else
                          ('finished — waiting' if p.participant.vars.get('tournament_ready_at') else 'in progress'),
                   can_withdraw=not frozen and not excluded(p.participant),
                   reason=p.participant.vars.get('withdrawal', {}).get('reason', '')) for p in players],
        finalization=session.vars.get('tournament_finalization'),
    )
