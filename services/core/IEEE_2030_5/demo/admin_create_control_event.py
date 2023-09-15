import argparse

# def pprint(obj: object, level: int = 0) -> None:
#     obj_type = type(obj)
#     print("\t" * level + f"{obj_type.__name__}")
#     level += 1
#     for o in fields(obj):
#         field_name = o.name
#         field_value = getattr(obj, field_name)
#         print("\t" * level + f"{field_name} => {field_value}")


# edl = get_end_device_list()

# print("End Device List")
# print("*" * 80)
# for o in edl.EndDevice:
#     pprint(o)
# print("*" * 80 + "\n")

# print("FSA List for End Device 0")
# print("*" * 80)
# fsa_list = get_fsa_list(end_device_index=0)
# pprint(fsa_list.FunctionSetAssignments)
# print("*" * 80 + "\n")

# ed = edl.EndDevice[0]




if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Update the 2030.5 server so the client will retrieve a new event.')
    
    parser.add_argument('server_config', help="Server configuration file to determine end device")
    parser.add_argument('--end_device_index', type=int, help="End device index to update", default=0)
    parser.add_argument('--der_index', type=int, help="DER index to update", default=0)
    parser.add_argument('--der_control_index', type=int, help="DER control index to update", default=0)
    parser.add_argument('--start-in-time', type=int, help="Start time in seconds from now", default=120)
    parser.add_argument('--duration', type=int, help="Duration in seconds", default=60)
    
    opts = parser.parse_args()
    
    from pathlib import Path
    
    if not Path(opts.server_config).exists():
        raise ValueError(f"Server config file {opts.server_config} does not exist")

    import os
    os.environ['SERVER_CONFIG'] = Path(opts.server_config).absolute().as_posix()
    
    from dataclasses import fields

    from data import (add_der_control, get_der_list, get_der_program_list, get_end_device, get_end_device_list,
                      get_fsa_list, get_mirror_usage_point_list, update_der_program_list, update_ders_by_end_device,
                      update_end_device_list)
    
    fsa = get_fsa_list(opts.end_device_index)
    print(fsa)
    # programs = get_der_program_list(opts.end_device_index)
    
    # print(programs)
    
    
    
    
    # der_list = get_der_list(opts.end_device_index)
    # print(der_list.DER[opts.der_index])

# import argparse
# import logging
# import time
# from datetime import datetime, timedelta
# from pathlib import Path
# import uuid

# import ieee_2030_5.models as m
# import requests
# import urllib3
# from ieee_2030_5 import dataclass_to_xml, xml_to_dataclass

# # Disable warnings about self-signed certificates
# urllib3.disable_warnings()
# logging.basicConfig(level=logging.DEBUG)

# _log = logging.getLogger(__name__)

# session = requests.Session()
# tlsdir = Path("~/tls").expanduser()
# session.cert = (str(tlsdir.joinpath("certs/admin.pem")), str(tlsdir.joinpath("private/admin.pem")))
# session.verify = str(tlsdir.joinpath("certs/ca.pem"))


# def get_url(endpoint, not_admin: bool = False) -> str:
#     if endpoint.startswith('/'):
#         endpoint = endpoint[1:]
#     if not_admin:
#         return f"https://127.0.0.1:8443/{endpoint}"
#     return f"https://127.0.0.1:8443/admin/{endpoint}"


# def _change_power_factor(new_pf):
#     global inverter_pf

#     current_time = int(time.mktime(datetime.utcnow().timetuple()))

#     ctrl_base = m.DERControlBase(opModConnect=True, opModMaxLimW=9500)
#     ctrl = m.DERControl(mRID="ctrl1mrdi", description="A control for the control list")
#     ctrl.DERControlBase = ctrl_base
#     ctrl.interval = m.DateTimeInterval(start=current_time + 10, duration=20)
#     ctrl.randomizeDuration = 180
#     ctrl.randomizeStart = 180
#     ctrl.DERControlBase.opModFixedW = 500
#     ctrl.DERControlBase.opModFixedPFInjectW = m.PowerFactorWithExcitation(
#         displacement=int(pf.value))

#     posted = dataclass_to_xml(ctrl)
#     _log.debug(f"POST\n{posted}")
#     resp = session.post(get_url("derp/0/derc"), data=posted)
#     # Post will have a response with the location of the DERControl
#     der_control_uri = resp.headers.get('Location')
#     _log.debug(f"GET\n{der_control_uri}")
#     resp = session.get(der_control_uri, not_admin=True)
#     _log.debug(f"{resp.text}")
#     # pfingect: m.DERControl = xml_to_dataclass(resp.text)
#     # inverter_pf = pfingect.DERControlBase.opModFixedPFInjectW.displacement
#     # status.content = updated_markdown()


# def get_control_event_default():
#     derbase = m.DERControlBase(opModConnect=True, opModEnergize=False, opModFixedPFInjectW=80)

#     time_plus_10 = int(time.mktime((datetime.utcnow() + timedelta(seconds=60)).timetuple()))

#     derc = m.DERControl(mRID=str(uuid.uuid4()),
#                         description="New DER Control Event",
#                         DERControlBase=derbase,
#                         interval=m.DateTimeInterval(duration=10, start=time_plus_10))

#     return dataclass_to_xml(derc)


# def _setup_event(element):
#     derbase = m.DERControlBase(opModConnect=True, opModEnergize=False, opModFixedPFInjectW=80)

#     time_plus_60 = int(time.mktime((datetime.utcnow() + timedelta(seconds=60)).timetuple()))

#     derc = m.DERControl(mRID=str(uuid.uuid4()),
#                         description="New DER Control Event",
#                         DERControlBase=derbase,
#                         interval=m.DateTimeInterval(duration=10, start=time_plus_60))
#     element.value = dataclass_to_xml(derc)