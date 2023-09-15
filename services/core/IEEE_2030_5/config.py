import os
from pathlib import Path

import yaml

if not os.environ.get('SERVER_CONFIG'):
    raise ValueError("SERVER_CONFIG environment variable must be set to the path of the server config file")

p = yaml.safe_load(Path(os.environ['SERVER_CONFIG']).read_text())

admin_vars = dict(
    HOST_2030_5=p['server'],
    PORT=p['https_port'],
    CA_CERT=Path(p['tls_repository']) / 'certs/ca.pem', 
    ADMIN_CERT=Path(p['tls_repository']) / 'certs/admin.pem',
    ADMIN_KEY=Path(p['tls_repository']) / 'private/admin.pem'
)

# Update this module's namespace with the keys that are in demo.config.yml
locals().update(admin_vars)
