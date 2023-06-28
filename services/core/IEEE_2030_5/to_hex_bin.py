import argparse
from ieee_2030_5.utils import decimal_to_binary_hex, binary_to_binary_hex, is_binary

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('toconvert', type=str, help='Number to convert to HexBinary accepted are binary or decimal.')
    parser.add_argument('--asdecimal', action='store_true', help='Use this flag to specify the input is decimal not binary.')
    
    opts = parser.parse_args()
    print(is_binary(opts.toconvert))
    if is_binary(opts.toconvert) and not opts.asdecimal:
        converted = binary_to_binary_hex(opts.toconvert)
    else:
        converted = decimal_to_binary_hex(opts.toconvert)
        
    print(converted)
