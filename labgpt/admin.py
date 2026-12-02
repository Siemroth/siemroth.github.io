"""Project-local integration with oTree authenticated admin views."""
from otree import settings
from otree.views import admin as otree_admin
from otree.views.cbv import enqueue_admin_message


def install_admin_actions():
    if getattr(otree_admin.AdminReport, '_labgpt_actions_installed', False):
        return
    original_post = otree_admin.AdminReport.post
    original_payments = otree_admin.SessionPayments.vars_for_template

    def report_post(self, request, **kwargs):
        if 'labgpt' not in self.session.config['app_sequence']:
            return original_post(self, request, **kwargs)
        if settings.AUTH_LEVEL and not self._is_logged_in():
            return self.redirect('Login')
        from .lifecycle import withdraw, WithdrawalError
        data = self.get_post_data()
        try:
            if data.get('action') != 'withdraw':
                raise WithdrawalError('Unknown researcher action.')
            if data.get('confirm') != 'yes':
                raise WithdrawalError('Confirm that this is a permanent withdrawal, not a temporary disconnection.')
            withdraw(self.session, data.get('participant_code', ''), data.get('reason', ''),
                     actor=f'admin:{settings.ADMIN_USERNAME}')
        except WithdrawalError as exc:
            enqueue_admin_message('danger', str(exc))
        else:
            enqueue_admin_message('success', 'Participant withdrawn. Their payment requires a manual decision.')
        return self.redirect('AdminReport', code=self.session.code)

    def payments_context(self):
        context = original_payments(self)
        context['labgpt_payment_rows'] = None
        if 'labgpt' in self.session.config['app_sequence']:
            from .lifecycle import final_players, payment_status, excluded
            players = final_players(self.session)
            context['labgpt_payment_rows'] = [dict(
                code=p.participant.code, label=p.participant.label or '',
                seat_number=p.participant.vars.get('seat_number') or '',
                progress=p.participant.current_page_(), status=payment_status(p),
                automatic=p.payment_finalized and not excluded(p.participant),
                bonus=p.participant.payoff_in_real_world_currency(),
                total=p.participant.payoff_plus_participation_fee()) for p in players]
            completed = [p for p in players if p.payment_finalized and not excluded(p.participant)]
            context['total_payments'] = sum(p.participant.payoff_plus_participation_fee() for p in completed)
            context['mean_payment'] = context['total_payments'] / len(completed) if completed else 0
        return context

    otree_admin.AdminReport.post = report_post
    otree_admin.AdminReport._labgpt_actions_installed = True
    otree_admin.SessionPayments.vars_for_template = payments_context
