from data import get_end_device_list, get_mirror_usage_point_list, get_fsa_list
from dataclasses import fields


def pprint(obj: object, level: int = 0) -> None:
    obj_type = type(obj)
    print("\t" * level + f"{obj_type.__name__}")
    level += 1
    for o in fields(obj):
        field_name = o.name
        field_value = getattr(obj, field_name)
        print("\t" * level + f"{field_name} => {field_value}")


edl = get_end_device_list()

print("End Device List")
print("*" * 80)
for o in edl.EndDevice:
    pprint(o)
print("*" * 80 + "\n")

print("FSA List for End Device 0")
print("*" * 80)
fsa_list = get_fsa_list(end_device_index=0)
pprint(fsa_list.FunctionSetAssignments)
print("*" * 80 + "\n")

ed = edl.EndDevice[0]
