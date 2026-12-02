import os

SESSION_CONFIG_DEFAULTS = dict(
    real_world_currency_per_point=1, participation_fee=5,
    question_seconds=75, reward=2.50,
    ai_cost=0.25, pool_cost=0.50, endowment=2.00, belief_max=2.00,
)
SESSION_CONFIGS = [
    dict(name='normal', display_name='LabGPT — Normal', environment='normal', num_demo_participants=6, app_sequence=['labgpt']),
    dict(name='baseline_no_ai', display_name='LabGPT — Baseline (no AI only)', environment='normal', num_demo_participants=6, app_sequence=['labgpt']),
    dict(name='time_pressure', display_name='LabGPT — Time pressure', environment='time_pressure', num_demo_participants=6, app_sequence=['labgpt']),
    dict(name='tournament', display_name='LabGPT — Tournament', environment='tournament', num_demo_participants=18, app_sequence=['labgpt']),
]
ROOMS = [dict(name='lab', display_name='LabGPT — Lab')]
LANGUAGE_CODE = 'en'
REAL_WORLD_CURRENCY_CODE = 'GBP'
USE_POINTS = False
ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = os.environ.get('OTREE_ADMIN_PASSWORD')
SECRET_KEY = os.environ.get('OTREE_SECRET_KEY', 'local-development-labgpt-change-for-deployment')
PARTICIPANT_FIELDS = ['seat_number']
SESSION_FIELDS = []
INSTALLED_APPS = ['otree']
