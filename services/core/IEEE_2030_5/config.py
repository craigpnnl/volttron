import yaml
from pathlib import Path

p = yaml.safe_load(
    Path("/home/d3m614/volttron/services/core/IEEE_2030_5/demo/demo.config.yml").read_text())

# Update this module's namespace with the keys that are in demo.config.yml
locals().update(p)
