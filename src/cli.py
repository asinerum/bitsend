from solsend.cli import main as bin_main, run as bin_run
from solsend.cli import *

from .core import *
from .legacy import *
from .environ import *

from . import do

user_cli_args = {}

def run(args, args_dict: dict=user_cli_args, input_func=input_data, do_module=do):
  bin_run(**locals())

def main(run_func=run, app_desc=APP_DESC, parse_func=parse_cli_args):
  bin_main(**locals())

if __name__ == "__main__":
  main()
