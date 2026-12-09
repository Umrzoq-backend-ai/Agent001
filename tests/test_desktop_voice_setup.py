import asyncio
from io import BytesIO
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

import pytest
from google import genai
from google.genai.errors import ClientError

from personal_agent import desktop_setup as setup


def test_hermes_bootstrap_inherits_tools_and_excludes_credentials(monkeypatch, tmp_path):
    monkeypatch.setattr(setup, 'HERMES_HOME', tmp_path / 'hermes-profile')
    monkeypatch.setenv('UV_CACHE_DIR', str(tmp_path / 'uv-cache'))
    for key in ('OPENAI_API_KEY', 'GEMINI_API_KEY', 'CODEX_HOME', 'ANTHROPIC_API_KEY',
                'GITHUB_TOKEN', 'HERMES_RUNTIME_DIR', 'PYTHONPATH'):
        monkeypatch.setenv(key, 'fixture-value')
    env = setup.bootstrap_environment()
    assert env['HERMES_HOME'] == str(tmp_path / 'hermes-profile')
    assert env['UV_CACHE_DIR'] == str(tmp_path / 'uv-cache')
    assert set(env.values()).isdisjoint({'fixture-value'})


@pytest.mark.asyncio
async def test_hermes_progress_uses_completed_stages_and_retries(monkeypatch):
    desktop = object.__new__(setup.DesktopSetup)
    desktop.install_task = None
    desktop.install_stages_done = set()
    desktop.hermes_ready = False
    desktop.wizard = setup.SetupWizard()
    reached = asyncio.Event()
    resume = asyncio.Event()

    async def prepare():
        if not resume.is_set():
            desktop.mark_install('repository', completed=True)
            reached.set()
            await resume.wait()
            raise ValueError('Sinov xatosi')

        desktop.mark_install('verify')

    async def credentials():
        pass

    monkeypatch.setattr(desktop, '_prepare_hermes', prepare)
    monkeypatch.setattr(desktop, 'check_ai_credentials', credentials)
    task = desktop.start_hermes()
    await asyncio.wait_for(reached.wait(), 1)
    assert desktop.start_hermes() is task
    assert desktop.install_progress['phase'] == 'running'
    assert desktop.install_progress['completed'] == 1
    assert not desktop.hermes_ready
    resume.set()
    with pytest.raises(ValueError, match='Sinov xatosi'):
        await task
    assert desktop.install_progress['phase'] == 'error'
    assert desktop.install_progress['completed'] == 1
    await desktop.prepare_hermes()
    assert desktop.hermes_ready
    assert desktop.install_progress['completed'] == len(setup.HERMES_STAGES)


async def test_rejected_api_key_does_not_replace_working_account(monkeypatch):
    desktop = object.__new__(setup.DesktopSetup)
    desktop.wizard = setup.SetupWizard()
    desktop.wizard.ensure_stopped = AsyncMock()
    desktop.wizard.configure = AsyncMock()
    desktop.ai_check = {}
    desktop.test_ai = AsyncMock(side_effect=ValueError('Model sinovi rad etildi.'))
    saved_secret = Mock()
    saved_config = Mock()
    monkeypatch.setattr(setup, 'save_secret', saved_secret)
    monkeypatch.setattr(setup, 'save_config', saved_config)
    with pytest.raises(ValueError, match='sinovi rad etildi'):
        await desktop.choose_ai('anthropic', 'claude-sonnet-4-6', 'sk-ant-api03-fixture-key')
    desktop.test_ai.assert_awaited_once_with(model='claude-sonnet-4-6', api=('anthropic','sk-ant-api03-fixture-key'))
    assert ('model.provider', 'anthropic') not in [call.args for call in desktop.wizard.configure.call_args_list]
    saved_secret.assert_not_called()
    saved_config.assert_not_called()


@pytest.mark.asyncio
async def test_install_log_parses_only_confirmed_stage_markers():
    desktop = object.__new__(setup.DesktopSetup)
    desktop.install_progress = {'phase':'idle'}
    desktop.install_stages_done = set()
    stdout = asyncio.StreamReader()
    raw = (b'A01_SETUP start installer\r\nA01_SETUP done installer\nA01_SETUP start repository\n'
           b'A01_TRANSFER 8388608\nA01_SETUP done unknown\n')
    stdout.feed_data(raw)
    stdout.feed_eof()
    process = Mock(stdout=stdout)

    async def wait():
        return 1

    process.wait = wait
    log = BytesIO()
    assert await desktop.read_installer(process, log) == 1
    assert log.getvalue() == raw
    assert desktop.install_progress['stage'] == 'repository'
    assert desktop.install_progress['completed'] == 1
    assert desktop.install_progress['transferred'] == 8388608


@pytest.mark.asyncio
async def test_gemini_authorization_key_reaches_live_session_and_is_saved(monkeypatch):
    key = 'AQ.fixture.only'
    client = Mock()
    seen = []
    saved = Mock()
    config = Mock()

    @asynccontextmanager
    async def connect(*, model, config):
        seen.append(model)
        yield object()

    async def close():
        pass

    client.aio.live.connect = connect
    client.aio.aclose = close
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    constructor = Mock(return_value=client)
    monkeypatch.setattr(genai, 'Client', constructor)
    monkeypatch.setattr(setup, 'save_secret', saved)
    monkeypatch.setattr(setup, 'save_config', config)

    result = await setup.DesktopSetup.voice(None, 'gemini', key, 'gemini-3.8-live')

    assert result == {'verified':True}
    constructor.assert_called_once_with(api_key=key, http_options={'api_version':'v1beta'})
    assert seen == ['gemini-3.8-live']
    saved.assert_called_once_with('GEMINI_API_KEY', key)
    assert config.call_args.args[0]['desktop_voice_verified']


@pytest.mark.asyncio
async def test_wrong_provider_key_stays_local(monkeypatch):
    constructor = Mock()
    monkeypatch.setattr(genai, 'Client', constructor)
    with pytest.raises(ValueError, match='Google AI Studio'):
        await setup.DesktopSetup.voice(None, 'gemini', 'sk-proj-fixture', 'gemini-3.8-live')
    with pytest.raises(ValueError, match='Gemini Live'):
        await setup.DesktopSetup.voice(None, 'openai', 'AQ.fixture.only', 'gpt-realtime-2.1')
    constructor.assert_not_called()


def test_google_auth_error_reports_reason_without_echoing_provider_payload():
    error = ClientError(400, {'error':{'status':'INVALID_ARGUMENT',
        'message':'A provider response may repeat the credential',
        'details':[{'reason':'API_KEY_INVALID'}]}})
    message = setup.gemini_connection_error(error)
    assert 'Google API kalitini qabul qilmadi' in message
    assert 'provider response' not in message


@pytest.mark.asyncio
async def test_gemini_ai_provider_saves_secret_and_isolates_runner(monkeypatch):
    from personal_agent import hermes_tasks as tasks

    desktop = object.__new__(setup.DesktopSetup)
    desktop.wizard = setup.SetupWizard()
    desktop.wizard.ensure_stopped = AsyncMock()
    desktop.wizard.configure = AsyncMock()
    desktop.ai_check = {}
    desktop.test_ai = AsyncMock(return_value={'text': 'Assalomu alaykum!'})
    saved_secret = Mock()
    saved_config = Mock()
    monkeypatch.setattr(setup, 'save_secret', saved_secret)
    monkeypatch.setattr(setup, 'save_config', saved_config)

    with pytest.raises(ValueError, match='Google AI Studio'):
        await desktop.choose_ai('gemini', 'gemini-2.5-flash', 'sk-proj-not-gemini')
    saved_secret.assert_not_called()

    result = await desktop.choose_ai('gemini', 'gemini-2.5-flash', 'AIzaSyFixtureKeyForGemini12345')
    assert result == {'text': 'Assalomu alaykum!'}
    desktop.test_ai.assert_awaited_once_with(model='gemini-2.5-flash', api=('gemini', 'AIzaSyFixtureKeyForGemini12345'))
    saved_secret.assert_called_once_with('GEMINI_API_KEY', 'AIzaSyFixtureKeyForGemini12345')
    assert saved_config.call_args.args[0]['hermes_provider'] == 'gemini'
    assert saved_config.call_args.args[0]['hermes_model'] == 'gemini-2.5-flash'
    assert ('model.provider', 'gemini') in [call.args for call in desktop.wizard.configure.call_args_list]

    captured = {}

    class Process:
        returncode = 0

        async def communicate(self, prompt):
            return b'{"type":"result","exit_code":0,"text":"OK"}', b''

    async def launch(*args, **kwargs):
        captured.update(args=args, env=kwargs['env'])
        return Process()

    monkeypatch.setattr(tasks.asyncio, 'create_subprocess_exec', launch)
    monkeypatch.setenv('GEMINI_API_KEY', 'AIzaSyEnvLeakKey1234567890')
    monkeypatch.setitem(tasks.CONFIG, 'hermes_provider', 'openai-codex')
    out = await tasks._run_task('probe', 'test', learn=False, source_trust='owner')
    assert out['ok']
    assert 'GEMINI_API_KEY' not in captured['env']

    monkeypatch.setitem(tasks.CONFIG, 'hermes_provider', 'gemini')
    monkeypatch.setitem(tasks.CONFIG, 'hermes_model', 'gemini-2.5-flash')
    monkeypatch.setattr(tasks, 'configured_secret', lambda name: 'AIzaSyConfigKey1234567890' if name == 'GEMINI_API_KEY' else None)
    out = await tasks._run_task('probe', 'test', learn=False, source_trust='owner')
    assert out['ok']
    assert captured['args'][captured['args'].index('--provider') + 1] == 'gemini'
    assert captured['env']['GEMINI_API_KEY'] == 'AIzaSyConfigKey1234567890'


@pytest.mark.asyncio
async def test_gemini_test_ai_syncs_and_restores_hermes_env(monkeypatch, tmp_path):
    from personal_agent import hermes_tasks as tasks

    hermes_dir = tmp_path / 'hermes-profile'
    hermes_dir.mkdir()
    monkeypatch.setattr(setup, 'HERMES_HOME', hermes_dir)
    assert setup.AI_MODELS['gemini'][0] == 'gemini-3.8-flash'

    desktop = object.__new__(setup.DesktopSetup)
    desktop.wizard = setup.SetupWizard()
    desktop.ai_credential = None

    async def ok_run(*args, **kwargs):
        assert (hermes_dir / '.env').is_file()
        assert 'AIzaSyGoodKey123456' in (hermes_dir / '.env').read_text(encoding='utf-8')
        return {'ok': True, 'text': 'Salom!'}

    monkeypatch.setattr(tasks, 'run_task', ok_run)
    res = await desktop.test_ai(model='gemini-3.8-flash', api=('gemini', 'AIzaSyGoodKey123456'))
    assert res == {'text': 'Salom!'}

    async def fail_run(*args, **kwargs):
        return {'ok': False, 'text': '', 'error': 'RESOURCE_EXHAUSTED 429 quota'}

    monkeypatch.setattr(tasks, 'run_task', fail_run)
    with pytest.raises(ValueError, match='limit yoki balans tugagan'):
        await desktop.test_ai(model='gemini-3.8-flash', api=('gemini', 'AIzaSyBadKey1234567'))
    assert 'AIzaSyBadKey1234567' not in (hermes_dir / '.env').read_text(encoding='utf-8')
    assert 'AIzaSyGoodKey123456' in (hermes_dir / '.env').read_text(encoding='utf-8')

    desktop._sync_hermes_provider_env('openai-codex', '')
    assert 'GEMINI_API_KEY' not in (hermes_dir / '.env').read_text(encoding='utf-8')


@pytest.mark.asyncio
async def test_prepare_hermes_runs_ensure_hermes_on_linux(monkeypatch, tmp_path):
    hermes_dir = tmp_path / 'hermes-profile'
    monkeypatch.setattr(setup, 'HERMES_HOME', hermes_dir)
    monkeypatch.setattr(setup, 'INSTALL_LOG', tmp_path / 'hermes-install.log')
    monkeypatch.setattr(setup, 'hermes_candidates', lambda: {})
    monkeypatch.setattr(setup, 'save_config', lambda data: None)
    monkeypatch.setattr(setup.sys, 'platform', 'linux')
    monkeypatch.delenv('HERMES_BIN', raising=False)

    launched = []

    class FakeProc:
        def __init__(self, args):
            self.returncode = 0
            self.args = args
            self.stdout = self
            self._lines = [b'A01_SETUP done complete\n']

        async def readline(self):
            return self._lines.pop(0) if self._lines else b''

        async def wait(self):
            return 0

    async def fake_exec(*args, **kwargs):
        launched.append(args)
        if args[0] == '/bin/bash':
            bin_dir = hermes_dir / 'bin'
            bin_dir.mkdir(parents=True, exist_ok=True)
            (bin_dir / 'hermes').write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
            monkeypatch.setattr(setup, 'hermes_candidates', lambda: {bin_dir / 'hermes': None})
        return FakeProc(args)

    async def fake_stop(proc):
        return None

    async def fake_wait_for(coro, timeout):
        return await coro

    # Fake stdout.read for the second probe after ensure-hermes.sh
    FakeProc.read = lambda self, n: asyncio.sleep(0, result=b'')

    monkeypatch.setattr(setup.asyncio, 'create_subprocess_exec', fake_exec)
    monkeypatch.setattr(setup.asyncio, 'wait_for', fake_wait_for)
    import personal_agent.setup_wizard as sw
    monkeypatch.setattr(sw, 'stop_process', fake_stop)

    desktop = object.__new__(setup.DesktopSetup)
    desktop.install_stages_done = set()
    desktop.install_progress = {}
    desktop.hermes_ready = False

    await desktop._prepare_hermes()
    from pathlib import Path
    assert launched[0][0] == '/bin/bash'
    assert Path(launched[0][1]).parts[-2:] == ('scripts', 'ensure-hermes.sh')
    assert Path(launched[1][0]).name == 'hermes'
    assert launched[1][1:] == ('config', 'set', 'auth.adopt_external_logins', 'false')
