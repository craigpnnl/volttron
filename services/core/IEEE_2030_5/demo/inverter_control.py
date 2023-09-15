# import gevent.monkey

# gevent.monkey.patch_all()
# import asyncio
# import asyncio_gevent

# asyncio.set_event_loop_policy(asyncio_gevent.EventLoopPolicy())
from functools import partial
import json
from nicegui import ui
from typing import Dict, Any
from blinker import signal
import atexit
from pathlib import Path
import asyncio
import shlex
import os
from fastapi import FastAPI, BackgroundTasks

inverter_model = {'status': 'off', 'energized': False}

background_processes = []


class BackgroundProcess:

    def __init__(self, command) -> None:
        self.process = None
        self.shell_cmd = command

    async def run_main(self):
        process = await asyncio.create_subprocess_exec(*shlex.split(self.shell_cmd),
                                                       stdout=asyncio.subprocess.PIPE,
                                                       stderr=asyncio.subprocess.PIPE,
                                                       env=dict(os.environ))
        output = ''
        while True:
            new = await process.stderr.readline()
            if not new:
                break
            output = new.decode()
            print(output.strip())
            await asyncio.sleep(0.1)


# async def create_process(command: str) -> None:
#     process = await asyncio.create_subprocess_exec(*shlex.split(command),
#                                                    stdout=asyncio.subprocess.PIPE,
#                                                    stderr=asyncio.subprocess.PIPE,
#                                                    env=dict(os.environ))
#     background_processes.append(process)
#     print("process id is", process.pid)
#     output = ''
#     while True:
#         new = await process.stderr.readline()
#         if not new:
#             break
#         output = new.decode()
#         print(output.strip())
#         await asyncio.sleep(0.5)
# if command.agent_output:
#     print(output.strip()) # new_agent_output(output.strip())

# try:
#     jsonparsed = json.loads(output)
#     if command.output_element is not None:
#         command.output_element().push(output.strip())
# except json.decoder.JSONDecodeError:
#     if not command.output_only_json:
#         command.output_element().push(output.strip())

#                                                    cwd=command.working_dir,
#                                                    env=dict(os.environ))
#process = subprocess.Popen(command.split(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
#cwd=command.working_dir,
#env=dict(os.environ))

# print(await process.stderr.read())

app = FastAPI()

# @app.get('/')
# def read_root():
#     return {'Hello': 'World'}
sync_data_task = BackgroundProcess(
    f'python3 {Path(__file__).parent / "inverter_model_watcher.py"}')


@app.on_event("startup")
async def startup_event():
    background_processes.append(asyncio.create_task(sync_data_task.run_main()))


# @app.on_event("shutdown")
# async def shutdown_event():
#     while background_processes:
#         t = background_processes.pop()
#         if t.done():
#             continue

#         t.cancel()
#         try:
#             await t
#         except asyncio.CancelledError:
#             print("Cancelled task")

#     await asyncio.sleep(0.1)

# app.add_event_handler("startup",
#                       create_process,
#                       command=f'python3 {Path(__file__).parent / "inverter_model_watcher.py"}')


#create_process(f'python3 {Path(__file__).parent / "inverter_model_watcher.py"}')
# process = await asyncio.create_subprocess_exec(*shlex.split(command.command),
#                                                    stdout=asyncio.subprocess.PIPE,
#                                                    stderr=asyncio.subprocess.STDOUT,
#                                                    cwd=command.working_dir,
#                                                    env=dict(os.environ))
class SwitchStates:

    def __init__(self):
        self.states = {}

    def set_state(self, name: str, value: bool) -> None:
        old_value = self.states.get(name)
        self.states[name] = value
        if old_value != value:
            signal("value_changed").send(name, old_value, value)

    def get_state(self, name: str) -> Any:
        return self.states.get(name)


class status_label(ui.label):

    def on_text_change(self, text: str) -> None:
        super().on_text_change(text)
        if text == 'ok':
            self.classes(replace='text-positive')
        else:
            self.classes(replace='text-negative')


@ui.page('/')
async def inverter_control():

    with ui.column():
        ui.label("Inverter Control")
        ui.switch("Enable / Disable",
                  value=True,
                  on_change=lambda e: signal('enable_disable_signal').send(e.value))
        ui.switch("On / Off", on_change=lambda e: signal('on_off_signal').send(e.value))
        ui.switch("Energized", on_change=lambda e: signal('energized_signal').send(e.value))

    # def _on_off_changed(value: bool) -> None:
    #     inverter_model['status'] = 'on' if value else 'off'
    #     if not value:
    #         inverter_model['energized'] = False

    #     send_command()

    # def _energized_changed(value: bool) -> None:
    #     print('energized_changed', value)
    #     send_command()

    def send_command() -> None:
        if switch_states.get_state('enable_disable'):
            with open('inverter_model.json', 'w') as f:
                f.write(json.dumps(inverter_model))

        # if inverter_model['status'] == 'on' and inverter_model['energized']:
        #     mode_value = 3 if inverter_model['status'] == 'on' and inverter_model['energized'] else 0
        #     agent.vip.rpc.call('')
        #     agent.vip.rpc.call('inverter', 'set_energized', True)
    def value_changed(for_key: str, old_value: Any, new_value: Any) -> None:
        if for_key == 'on_off':
            if new_value:
                if new_value == 'off':
                    switch_states.set_state('energized', False)

        if switch_states.get_state('enable_disable'):
            signal('send_command').send()

    switch_states = SwitchStates()

    signal('on_off_signal').connect(partial(switch_states.set_state, 'on_off'))
    signal('energized_signal').connect(partial(switch_states.set_state, 'energized'))
    signal('enable_disable_signal').connect(partial(switch_states.set_state, 'enable_disable'))
    signal('value_changed').connect(value_changed)
    signal('send_command').connect(send_command)

    def show_process():
        for p in background_processes:
            if p.returncode is None:
                print(f"{p} still running")
            else:
                print(f"{p} finished with {p.returncode}")


def _exit_background_tasks() -> None:
    print("Cleanup")
    for p in background_processes:
        try:
            p.cancel()
        except Exception as e:
            print(e)

    asyncio.sleep(5)
    #print('exit_background_tasks')


atexit.register(lambda: _exit_background_tasks())

ui.run_with(app=app)
