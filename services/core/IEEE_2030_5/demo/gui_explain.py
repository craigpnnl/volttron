from __future__ import annotations

import asyncio
import atexit
import json
import os
import platform
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from queue import Queue
from threading import Thread
from time import sleep
from typing import Any

from nicegui import app, background_tasks, ui


class MyProc(Thread):
    def __init__(self, cmd: LabeledCommand, output: Queue):
        super().__init__()
        self.cmd = cmd   
        self.daemon = True     
        self.start()
        self.output: Queue = output
        
    def run(self):
        print(self.cmd.command)
        process = subprocess.Popen(shlex.split(self.cmd.command), 
                                   cwd=self.cmd.working_dir, 
                                   env=dict(os.environ),
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE,
                                   text=True)
        while process.returncode is None:
            data = ""
            for line in process.stdout.readline():
                print(line)
                data += line
                #print(f"The line is: {line}")
                #self.output.put(json.loads(line.decode('utf-8')))
                #sleep(1)
            #print(f"The data is: {data}")
            self.output.put(json.loads(data))
            process.poll()
        #print("The process is done")

class MyProcs:
    def __init__(self):
        
        self.procs = []
        self.queues = []
        
    def run_proc(self, cmd: LabeledCommand):
        queue: Queue = Queue(100)
        self.queues.append(queue)
        
        self.procs.append(MyProc(cmd, queue))
        
    def empty(self, index) -> bool:
        return self.queues[index].empty()
    
    def get(self, index) -> dict:
        q = self.queues[index]
        return q.get_nowait()
        #return self.queues[index].get_no.get()

@dataclass
class LabeledCommand:
    label: str
    command: str
    working_dir: str = str(Path(__file__).parent)
    output_only_json: bool = True
    
cmd = LabeledCommand("My Listener", f'{sys.executable} /home/os2004/repos/volttron/services/core/IEEE_2030_5/demo/my_listener.py "devices/inverter1/all"')


procs = MyProcs()
procs.run_proc(cmd)

def check_output():
    if not procs.empty(0):
        result = procs.get(0)[0]
        real_power_label.text = f"Real Power: {result['INV_REAL_PWR']}"
        real_power_label.update()
        
        
with ui.row():
    ui.timer(1, lambda: check_output())
    ui.label("Inverter Log")
    publish_log = ui.log(max_lines=2000).props('cols=120').classes('w-full h-20')
    
    real_power_label = ui.label("Real Power: ")
    

# NOTE on windows reload must be disabled to make asyncio.create_subprocess_exec work
# (see https://github.com/zauberzeug/nicegui/issues/486)
ui.run(reload=False, uvicorn_logging_level='debug')