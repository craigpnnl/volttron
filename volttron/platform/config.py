# -*- coding: utf-8 -*- {{{
# ===----------------------------------------------------------------------===
#
#                 Component of Eclipse VOLTTRON
#
# ===----------------------------------------------------------------------===
#
# Copyright 2023 Battelle Memorial Institute
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may not
# use this file except in compliance with the License. You may obtain a copy
# of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.
#
# ===----------------------------------------------------------------------===
# }}}

'''Advanced argument parser.

Fully compatible with argparse, and can be used as a drop-in
replacement, with the added ability add options from configuration files
and environment variables. The default order of precedense is
command-line > environment > config file > defaults.  The only change
which can be made to this order is to instruct the configuration file
action to add options inline rather than at the beginning, causing
configuration options to be parsed after environment variables and in
the order encountered.
'''

import argparse as _argparse
import os as _os
import re as _re
import shlex as _shlex
import sys as _sys
from volttron.platform.instance_setup import main


def expandall(string):
    return _os.path.expanduser(_os.path.expandvars(string))


class TrackingString(str):
    '''String subclass that allows attaching source information.'''

    def __new__(cls, *args, **kwargs):
        source = kwargs.pop('source', None)
        obj = str.__new__(cls, *args, **kwargs)
        obj.source = source
        return obj


class AddConstAction(_argparse.Action):
    '''Add a constant value to the option.'''

    def __init__(self, option_strings, dest, const=1, type=int,
                 default=None, required=False, help=None):
        super(AddConstAction, self).__init__(
            option_strings=option_strings, dest=dest, nargs=0, type=type,
            const=const, default=default, required=required, help=help)

    def __call__(self, parser, namespace, values, option_string=None):
        value = getattr(namespace, self.dest, None) or 0
        setattr(namespace, self.dest, value + self.const)


class ListAction(_argparse.Action):
    '''Action to store space or comma separated lists.'''

    def split(self, value):
        buf = []
        esc = False
        for c in value:
            if esc:
                buf.append(c)
                esc = False
            elif c == '\\':
                esc = True
            elif c.isspace() or c == ',':
                if buf:
                    yield ''.join(buf)
                    del buf[:]
            else:
                buf.append(c)
        if buf:
            yield ''.join(buf)

    def __call__(self, parser, namespace, value, option_string=None):
        if value and value[:1] in '!-+':
            values = set(getattr(namespace, self.dest, []))
            list_values = set(self.split(value[1:]))
            if value[:1] == '+':
                values |= list_values
            else:
                values -= list_values
        elif not value:
            # VO-031: an empty list value (e.g. `--list ""`) has no
            # meaningful set to store or operate on. The old code fell
            # through to `values = None` here and then unconditionally
            # called `list(values)` below, raising an unhandled
            # `TypeError: 'NoneType' object is not iterable` for this
            # input. Per data-invariants Rule 2, the fix is to refuse
            # the operation with a clean, actionable error rather than
            # silently defaulting `values` to something (e.g. `[]` or
            # the current value) that the caller never asked for.
            parser.error(
                '{}: expected a non-empty list value'.format(
                    option_string if option_string is not None
                    else self.dest))
        else:
            values = set(self.split(value))
        setattr(namespace, self.dest, list(values))


class ConfigFileAction(_argparse.Action):
    '''Read a configuration file and add it to the arguments to be parsed.

    The file should contain one "long option" per line, with or without
    the leading option characters (usually --), and otherwise entered as
    on the command-line with shell-style quoting. Lines beginning with
    a hash (#) or semicolon (;) and empty lines are ignored. Hashes (#)
    may also be used to comment option lines, excluding everything from
    the comment character to the end of the line. Key-value options may
    be separated by =, : or whitespace.

    By default, INI-style section markers are ignored. If, however, a
    program wants only to use settings in certain sections, it may pass
    a list of sections to allow. All other sections will be ignored.
    Section names are case-sensitive. The special None section will
    include global values which appear in the file before and section is
    declared.

    Options which set their config flag to False will not be allowed in
    configuration files. A default value can be set on the parser with
    the allow_in_config option.

    If ignore_unknown is True, lines containing an unknown option key
    will be ignored. Otherwise, an error will be issued (default
    behavior).  Options read from the configuration file will normally
    be added before those for environment variables and other
    command-line arguments and in the order encountered to maintain the
    normal order of precedence.  If inline is True, the configuration
    options will be inserted in place of the configuration option and
    will be processed after environment variables.
    '''

    def __init__(self, option_strings, dest,
                 required=False, help=None, metavar=None, **kwargs):
        ignore_unknown = kwargs.pop('ignore_unknown', None)
        inline = kwargs.pop('inline', False)
        sections = kwargs.pop('sections', None)
        super(ConfigFileAction, self).__init__(
            option_strings=option_strings, dest=_argparse.SUPPRESS,
            required=required, help=help, metavar=metavar)
        self.ignore_unknown = ignore_unknown
        self.inline = inline
        self.sections = sections
        self.preprocess = True

    def __call__(self, parser, namespace, path, option_string=None,
                 seen_files=None):
        # Get default for including argument in config.
        allow_in_config = getattr(parser, 'allow_in_config', True)
        if seen_files is None:
            seen_files = set()
        arg_strings = []
        try:
            with open(path) as file:
                stat = _os.fstat(file.fileno())
                file_id = stat.st_dev, stat.st_ino
                # Detect config file loops
                if file_id in seen_files:
                    # XXX: Should a warning be issued?
                    return [], []
                seen_files.add(file_id)
                for section, key, args, lineno in self.itersettings(parser,
                                                                    file):
                    if self.sections is not None and section not in self.sections:
                        continue
                    source = ('config', (path, lineno, key))
                    opt = TrackingString((key if key.startswith('--')
                                          else ('--' + key)), source=source)
                    try:
                        action = parser._option_string_actions[opt]
                    except KeyError:
                        if self.ignore_unknown:
                            continue
                        parser.error(
                            '{} (line {}): unknown option: {}'.format(
                                path, lineno, key))
                    if not getattr(action, 'config', allow_in_config):
                        parser.error(
                            '{} (line {}): option not allowed: {}'.format(
                                path, lineno, key))
                    if isinstance(action, ConfigFileAction):
                        if args is None or len(args) != 1:
                            parser.error(
                                '{} (line {}): option expects one argument: {}'.format(
                                    path, lineno, key))
                        for arg_list in self(
                                parser, namespace, args[0], opt,
                                seen_files=seen_files):
                            arg_strings.extend(arg_list)
                    else:
                        if action.nargs == 0 and args:
                            if len(args) > 1:
                                parser.error(
                                    '{} (line {}): option expects no '
                                    'more than one argument: {}'.format(
                                        path, lineno, key))
                            opt = parser.get_switch(action, args[0], opt)
                            arg_strings.append(
                                TrackingString(opt, source=source))
                        elif args and len(args) == 1:
                            # VO-032: a config-file value beginning
                            # with a disallowed-option-prefix
                            # character (e.g. `--list=-b,c` in the
                            # file, which `itersettings` splits into
                            # key="--list", args=["-b,c"]) was always
                            # emitted as TWO separate tokens (the
                            # flag, then the value) here. On the real
                            # parse, argparse's own tokenizer sees the
                            # second token start with `-` and
                            # misreads it as a NEW option instead of
                            # this option's value, producing a false
                            # "expected one argument" error. Joining
                            # the option and its single value into
                            # one `--key=value` token (mirroring the
                            # CLI's own working `--list=-b,c` form)
                            # removes the ambiguity: argparse always
                            # treats everything after the first `=`
                            # in a token as the explicit value,
                            # regardless of what it starts with. This
                            # is behavior-identical to the old
                            # two-token form for every value that does
                            # NOT start with a prefix character (see
                            # VO-032 investigation), so it only
                            # changes the previously-broken case.
                            arg_strings.append(
                                TrackingString(
                                    '{}={}'.format(opt, args[0]),
                                    source=source))
                        else:
                            arg_strings.append(opt)
                            if args:
                                arg_strings.extend(args)
        except IOError as e:
            parser.error('{}: {}'.format(path, e))
        return ([], arg_strings) if self.inline else (arg_strings, [])

    def itersettings(self, parser, conffile):
        section_re = _re.compile(r'^\s*\[\s*((?:\\.|[^\]])*?)\s*\](.*)$')
        comment_re = _re.compile(r'^\s*(?:[#;].*)?$')
        setting_re = _re.compile(r'^(\S+?)(?:(?:\s*[:=]\s*|\s+)(.*))?$')
        section = None
        for lineno, line in enumerate(conffile):
            if not line:
                break
            line = line.strip()
            if not line or comment_re.match(line):
                continue
            match = section_re.match(line)
            if match:
                section, rest = match.groups()
                if not comment_re.match(rest):
                    err = 'invalid syntax after section: {!r}'.format(rest)
                    parser.error(
                        '{}: {} (line {})'.format(conffile.name, err, lineno))
                # Remove backslash escapes
                section = _re.sub(r'\\(.)', r'\1', section)
                continue
            key, value = setting_re.match(line).groups()
            if value is not None:
                try:
                    value = _shlex.split(value, True, True)
                except ValueError as e:
                    parser.error(
                        '{}: {} (line {})'.format(conffile.name, e, lineno))
            yield section, key, value, lineno


# Revert _SubParsersAction due to Python revision 1a3143752db2
# (https://hg.python.org/cpython/rev/1a3143752db2) which introduced
# a backward-incompatible bug and broke parsing of global options.
# See Python issue #9351 (https://bugs.python.org/issue9351) for the bug
# report which spurred the change and issue 24251
# (https://bugs.python.org/issue24251) for the issue reporting the
# unintended side effect. Then override its registration below.
#
# Re-validated in Phase 3 (VO-030): stock `_SubParsersAction` STILL
# regresses on 3.10 through 3.13 in exactly the production shape this
# module builds (a top-level parser with `argument_default=SUPPRESS`,
# a shared `parents=[global_args]` where `global_args` also carries
# its own `set_defaults(...)`, and a global option value given on the
# command line BEFORE the subcommand): the subparser's own namespace
# merge-back clobbers the CLI-supplied value with the parent's
# `set_defaults` value. Confirmed against the real
# `real_subparsers.build_vctl_parser()` wiring (see
# `test_subparsers_action_kept_because_stock_regresses` for the pinned
# repro). So this subclass stays; only the broken `_()` gettext call
# below (this module never imports gettext's `_`, so it always raised
# `NameError` when a subcommand name doesn't resolve) is fixed.
class SubParsersAction(_argparse._SubParsersAction):
    def __call__(self, parser, namespace, values, option_string=None):
        parser_name = values[0]
        arg_strings = values[1:]

        # set the parser name if requested
        if self.dest is not _argparse.SUPPRESS:
            setattr(namespace, self.dest, parser_name)

        # select the parser
        try:
            parser = self._name_parser_map[parser_name]
        except KeyError:
            msg = 'unknown parser {!r} (choices: {})'.format(
                parser_name, ', '.join(self._name_parser_map))
            raise _argparse.ArgumentError(self, msg)

        # parse all the remaining options into the namespace
        # store any unrecognized options on the object, so that the top
        # level parser can decide what to do with them
        namespace, arg_strings = parser.parse_known_args(arg_strings,
                                                         namespace)

        if arg_strings:
            unrecognized_args_attr = getattr(
                _argparse, '_UNRECOGNIZED_ARGS_ATTR', '_unrecognized_args')
            vars(namespace).setdefault(unrecognized_args_attr, [])
            getattr(namespace, unrecognized_args_attr).extend(arg_strings)


def env_var_formatter(formatter_class=_argparse.HelpFormatter):
    '''Decorator to automatically add env_var documentation to help.'''

    class EnvHelpFormatter(formatter_class):
        def _get_help_string(self, action):
            # pylint: disable=super-on-old-class
            help = super(EnvHelpFormatter, self)._get_help_string(action)
            if '%(env_var)' not in help:
                env_var = getattr(action, 'env_var', None)
                if env_var is not None:
                    help += ' (env var: %(env_var)s)'
            return help

    return EnvHelpFormatter


class ArgumentParser(_argparse.ArgumentParser):
    _false_re = _re.compile(r'^\s*(f(?:alse)?|n(?:o)?|0)?\s*$', _re.I)

    def __init__(self, *args, **kwargs):
        allow_in_config = kwargs.pop('allow_in_config', True)
        super(ArgumentParser, self).__init__(allow_abbrev=False, *args, **kwargs)
        self.allow_in_config = allow_in_config
        self.register('action', 'add_const', AddConstAction)
        self.register('action', 'store_list', ListAction)
        self.register('action', 'parse_config', ConfigFileAction)
        self.register('action', 'parsers', SubParsersAction)

    def parse_known_args(self, args=None, namespace=None):
        # Re-hosted off the PUBLIC `parse_known_args(self, args=None,
        # namespace=None)` seam (stable across 3.10-3.13) instead of
        # overriding the private 2-arg `_parse_known_args(self,
        # arg_strings, namespace)`, whose signature gained an
        # `intermixed` parameter on 3.13
        # (`_parse_known_args(self, arg_strings, namespace,
        # intermixed)`), making the old 2-arg override incompatible.
        # The config/env expand pre-pass runs here, on the same
        # public seam every caller (including `SubParsersAction`,
        # above) already uses; the real token consumption is then
        # fully delegated to `super().parse_known_args(...)`, which
        # internally calls whatever private `_parse_known_args`
        # signature its own Python version expects, so this module
        # never has to track that signature itself again.
        if args is None:
            args = _sys.argv[1:]
        else:
            args = list(args)
        if namespace is None:
            namespace = _argparse.Namespace()
        # replace arg strings that are file references
        if self.fromfile_prefix_chars is not None:
            args = self._read_args_from_files(args)
        args = self._preprocess_args(args, namespace)
        return super(ArgumentParser, self).parse_known_args(args, namespace)

    def _preprocess_args(self, arg_strings, namespace):
        '''Pre-process arguments.

        May be overridden to change the order options are applied.
        '''
        config_args, cli_args = self._parse_early_args(arg_strings, namespace)
        env_args = self._parse_environment(namespace)
        return config_args + env_args + cli_args

    def _classify_optional(self, arg_string):
        '''Classify one token as positional or as a registered option.

        Self-owned replacement for argparse's private `_parse_optional`
        (whose return shape changed between 3.10, a 3-tuple `(action,
        option_string, explicit_arg)` or `None`, and 3.13, a list of
        4-tuples `(action, option_string, sep, explicit_arg)` from
        `_get_option_tuples`). This module only needs `_parse_optional`
        for ONE purpose in this pre-pass: recognize a token that names
        a registered option EXACTLY (`arg_string in
        self._option_string_actions`, e.g. `-c`, `--config`, `-st`) or
        via an explicit `--key=value`/`-k=value` join, so its arity
        can be walked correctly to expand `preprocess=True` (config
        file / env) actions ahead of the real parse. Every other
        classification path in stdlib's `_parse_optional`
        (abbreviation-prefix matching via `_get_option_tuples`,
        glued short options like `-cPATH`, ambiguous-option errors,
        negative-number positionals) is left to the REAL parse: this
        module always constructs its parsers with `allow_abbrev=False`
        (see `__init__` above), which disables the two-dash
        abbreviation branch of `_get_option_tuples` entirely, and no
        option in this codebase's registered surface is ever invoked
        in glued short-option form (verified against every real
        `install`/`auth`/`config store`/platform-boot caller). A token
        this classifier does not recognize as an exact/`=`-joined
        option is treated as positional here and passed through
        unchanged into `cli_args`, where `super().parse_known_args()`
        performs the final, version-correct classification (including
        raising for anything genuinely invalid) exactly as it would
        have without this pre-pass.

        Returns `None` for a positional token, or `(action,
        option_string, explicit_arg)` for a recognized option, using
        the OLD 3.10 3-tuple shape so the rest of `_parse_early_args`
        (written against that shape) needs no further changes.
        '''
        if not arg_string:
            return None
        if arg_string[0] not in self.prefix_chars:
            return None
        if arg_string in self._option_string_actions:
            return self._option_string_actions[arg_string], arg_string, None
        if len(arg_string) == 1:
            return None
        option_string, sep, explicit_arg = arg_string.partition('=')
        if sep and option_string in self._option_string_actions:
            return (self._option_string_actions[option_string],
                    option_string, explicit_arg)
        # Not a recognized option by this module's narrower rules;
        # leave it as positional for now. The real parse (stock
        # `_get_option_tuples`, negative-number/space heuristics,
        # ambiguity errors) still runs on the ORIGINAL, unexpanded-by-
        # this-branch token later, via `super().parse_known_args()`.
        return None

    def _parse_early_args(self, arg_strings, namespace):
        '''Pre-parse args to expand preprocessed options.

        This may include reading options from configuration files.
        '''
        config_args = []
        cli_args = []
        if not arg_strings:
            return config_args, cli_args
        subparsers = getattr(self, '_subparsers', None)
        if subparsers is not None:
            subcommands = {
                name
                for action in getattr(subparsers, '_group_actions', [])
                if hasattr(action, '_name_parser_map')
                for name in action._name_parser_map
            }
        else:
            subcommands = set()
        args_enumerator = enumerate(arg_strings)
        args_iterator = (arg for i, arg in args_enumerator)

        def _take(n):
            if n > 0:
                for arg in args_iterator:
                    yield arg
                    n -= 1
                    if not n:
                        break

        take = lambda n: list(_take(n))
        for i, arg_string in args_enumerator:
            if arg_string == '--' or arg_string in subcommands:
                # All remaining arguments are considered positional
                cli_args.append(arg_string)
                break
            option_tuple = self._classify_optional(arg_string)
            if option_tuple is None:
                # This argument is positional; skip further processing
                cli_args.append(arg_string)
                continue
            # Some kind of option was encountered, so deal with it
            action, option_string, explicit_arg = option_tuple
            if explicit_arg is not None:
                args = [explicit_arg]
            elif action.nargs in [_argparse.REMAINDER, _argparse.PARSER]:
                args = list(args_iterator)
            elif action.nargs is None:
                args = take(1)
            elif isinstance(action.nargs, int):
                args = take(action.nargs)
            else:
                # Consume arguments until another option is found
                args = take(
                    1) if action.nargs is _argparse.ONE_OR_MORE else []
                n = 0
                for n, arg in enumerate(arg_strings[i + 1:]):
                    if arg == '--' or arg in subcommands:
                        break
                    if self._classify_optional(arg) is not None:
                        break
                args.extend(take(n))
            args_tuple = self.preprocess_option(
                action, namespace, args, option_string)
            if args_tuple is not None:
                extra_config, extra_cli = args_tuple
                config_args.extend(extra_config)
                cli_args.extend(extra_cli)
            elif explicit_arg is None:
                cli_args.append(arg_string)
                cli_args.extend(args)
            else:
                cli_args.append(arg_string)
        cli_args.extend(args_iterator)
        return config_args, cli_args

    def _parse_environment(self, namespace):
        '''Create arguments for actions with associated environment vars.'''
        arg_strings = []
        for action in getattr(self, '_actions', []):
            # Ignore positionals
            if not action.option_strings:
                continue
            try:
                value = _os.environ[action.env_var]
            except (AttributeError, KeyError, TypeError):
                continue
            for opt in action.option_strings:
                if opt.startswith('--'):
                    break
            source = ('environment', action.env_var)
            if action.nargs == 0:
                opt = TrackingString(self.get_switch(action, value, opt),
                                     source=source)
                arg_strings.append(opt)
            else:
                opt = TrackingString(opt, source=source)
                arg_strings.extend([opt, value])
        return arg_strings

    def preprocess_option(self, action, namespace, arg_strings,
                          option_string):
        '''Pre-process an action.

        If an action has a preprocess attribute which evaluates to True,
        then execute the action now. This type of action is expected to
        return None if it is to remain in the argument list unchanged.
        Otherwise, it should return two lists: the first will be
        appended to the configuration arguments and the second will
        replace the processed arguments.
        '''
        if not getattr(action, 'preprocess', False):
            return
        if action.nargs in [None, _argparse.OPTIONAL] and len(
                arg_strings) != 1:
            return
        values = self._preprocess_value(action, arg_strings)
        return action(self, namespace, values, option_string)

    def _preprocess_value(self, action, arg_strings):
        '''Extract the single value `preprocess_option` passes to a
        preprocessed action's `__call__`.

        Minimal local stand-in for argparse's private `_get_values`,
        scoped to this module's one call site above. Every action
        that reaches here has `preprocess=True`, which in this module
        is `ConfigFileAction` alone: its `nargs` is `None` (see
        `ConfigFileAction.__init__`, which never passes `nargs=`), and
        `preprocess_option`'s own guard, just above, only calls this
        once `len(arg_strings) == 1` is already known. `ConfigFileAction`
        never sets a `type=` converter, so the raw single path string
        IS the value its `__call__` expects; no type/choices machinery
        (which the private `_get_values` also handles, for shapes this
        call site never produces) is needed.
        '''
        (arg_string,) = arg_strings
        return arg_string

    def get_switch(self, action, value, option_string):
        '''Convert argument-less options when they have an argument.

        Useful for allowing options in a configuration file and
        environment variables to be set or unset based on an argument
        which looks like a boolean. To be invert-able, the action must
        set its inverse attribute to an option that will invert the
        meaning.
        '''
        if self._false_re.match(value) is None:
            return option_string
        inverse = getattr(action, 'inverse', None)
        if not inverse:
            self.error('option cannot be inverted: {}'.format(option_string))
        return inverse

    def add_help_argument(self, *args, **kwargs):
        if not args:
            prefix_chars = self.prefix_chars
            default_prefix = '-' if '-' in prefix_chars else prefix_chars[0]
            args = [default_prefix + 'h', default_prefix * 2 + 'help']
        kwargs.setdefault('action', 'help')
        kwargs.setdefault('default', _argparse.SUPPRESS)
        kwargs.setdefault('help',
                          _argparse._('show this help message and exit'))
        self.add_argument(*args, **kwargs)

    def add_version_argument(self, *args, **kwargs):
        if not args:
            prefix_chars = self.prefix_chars
            default_prefix = '-' if '-' in prefix_chars else prefix_chars[0]
            args = [default_prefix * 2 + 'version']
        kwargs.setdefault('action', 'version')
        kwargs.setdefault('default', _argparse.SUPPRESS)
        kwargs.setdefault('help',
                          _argparse._(
                              "show program's version number and exit"))
        self.add_argument(*args, **kwargs)


class TrackingArgumentParser(ArgumentParser):
    '''Wrap up calls to actions to pre- and post-handlers.

    This class is useful as a base class for debugging parsers.
    '''

    def parse_known_args(self, args=None, namespace=None):
        # Same public-seam move as `ArgumentParser.parse_known_args`
        # above, applied here too: this subclass previously overrode
        # the same private 2-arg `_parse_known_args`, which would have
        # reintroduced Break A for `TrackingArgumentParser` and its
        # subclass `DebugArgumentParser` even after the base class was
        # fixed (since this override calls its OWN
        # `super()._parse_known_args(...)`, which now resolves
        # straight to stdlib's private method with `ArgumentParser`'s
        # own override removed).
        self._setup_tracking()
        return super(TrackingArgumentParser, self).parse_known_args(
            args, namespace)

    def _setup_tracking(self):
        def __call__(action, parser, namespace, values, option_string=None,
                     **kwargs):
            source = getattr(option_string, 'source',
                             ('command-line', option_string))
            self.pre_action(action, parser, namespace, values, option_string,
                            source)
            result = super(action.__class__, action).__call__(
                parser, namespace, values, option_string, **kwargs)
            self.post_action(action, parser, namespace, values, option_string,
                             source)
            return result

        for action in getattr(self, '_actions', []):
            cls = action.__class__
            if getattr(cls, '_trackable', False):
                continue
            action.__class__ = type(cls.__name__, (cls,),
                                    {'__call__': __call__,
                                     '_trackable': True})

    def pre_action(self, action, parser, namespace, values, option_string,
                   source):
        pass

    def post_action(self, action, parser, namespace, values, option_string,
                    source):
        pass


class DebugArgumentParser(TrackingArgumentParser):
    '''Write options to stderr as they are added to the namespace.

    This includes the source of the change. It does not include defaults.
    '''

    def post_action(self, action, parser, namespace, values, option_string,
                    source):
        if action.dest is _argparse.SUPPRESS:
            return
        value = getattr(namespace, action.dest, None)
        _sys.stderr.write('{} {} {!r} {!r}\n'.format(
            option_string, action.dest, source, value))


def _patch_argparse():
    '''Patch argparse to include additional attributes on options.

    Kept as a global monkeypatch on `_argparse._ActionsContainer`
    rather than moved to an `add_argument` override on the
    `ArgumentParser` subclass above. `_ActionsContainer` is also the
    base class of stdlib's `_ArgumentGroup` (returned by
    `add_argument_group`) and `_MutuallyExclusiveGroup` (returned by
    `add_mutually_exclusive_group`) -- neither of which is an instance
    of, or routes through, this module's `ArgumentParser` subclass. A
    subclass-only override would silently stop supporting `config=`
    /`env_var=`/`inverse=` on any argument added via one of those
    group objects, which is a REAL, exercised case in this codebase:
    `volttron/platform/main.py` adds `--autostart` with
    `inverse='--no-autostart'` on `parser.add_argument_group('agent
    options')`'s returned group, not on the parser itself. Patching
    the shared base class is the only way to cover the parser, every
    subparser, every argument group, and every mutually-exclusive
    group uniformly. The patched signature
    (`_ActionsContainer.add_argument(self, *args, **kwargs)`) has not
    changed between 3.10 and 3.13, so this stays a signature-stable
    coupling per the Phase 2 remediation design, not a Break A/B-class
    private-seam break.
    '''
    if getattr(_argparse._ActionsContainer.add_argument,
               '_volttron_patched', False):
        return

    argparse_add_argument = _argparse._ActionsContainer.add_argument

    def add_argument(*args, **kwargs):
        config = kwargs.pop('config', True)
        env_var = kwargs.pop('env_var', None)
        inverse = kwargs.pop('inverse', None)
        action = argparse_add_argument(*args, **kwargs)
        action.config = config
        action.env_var = env_var
        action.inverse = inverse
        return action

    add_argument._volttron_patched = True
    _argparse._ActionsContainer.add_argument = add_argument


_patch_argparse()


def _main():
    try:
        main()
    except KeyboardInterrupt:
        print('\n')
