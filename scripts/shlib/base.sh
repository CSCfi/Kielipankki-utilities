# -*- coding: utf-8 -*-

# shlib/base.sh
#
# Generic initialization code for Bourne shell scripts: temporary
# directory and tab and newline characters
#
# Also loads shlib/cleanup.sh, which removes the temporary directory
# at exit.


# The tab character
tab='	'

# The newline (linefeed) character
nl='
'


# Re-execute the script with SIGPIPE set to the default action if it
# was started with SIGPIPE ignored (inherited from the calling process,
# as from some Python programs and job runners). Otherwise, a command
# writing to a pipe whose reader has exited (such as cmd in "cmd |
# head -1") would print "Broken pipe" errors and fail instead of being
# terminated silently. A shell cannot reset a signal ignored on entry,
# so the reset is done with Perl.
#
# The script is re-executed only:
# - on Linux (as /proc/$$/status is used to find out if SIGPIPE is
#   ignored)
# - once (_SHLIB_SIGPIPE_RESET is set to the process id, which exec
#   keeps)
# - if the shell is non-interactive and running a script that loads
#   shlib outside functions
# - if shlib_no_sigpipe_reset is empty (it should be set in a script
#   that modifies its positional parameters before loading shlib, as
#   they are passed to the re-executed script)

# _shlib_sigpipe_ignored
#
# Return true if SIGPIPE is ignored in the current shell (signal 13:
# bit 12 of the SigIgn mask in /proc/$$/status), false otherwise or if
# it cannot be determined.
_shlib_sigpipe_ignored () {
    local key value
    [ -r /proc/$$/status ] || return 1
    while read -r key value; do
        if [ "$key" = "SigIgn:" ]; then
            [ $(( 0x$value >> 12 & 1 )) = 1 ]
            return
        fi
    done < /proc/$$/status
    return 1
}

# _shlib_in_toplevel_script
#
# Return true if the shell is non-interactive and running script $0,
# and (in Bash) shlib is loaded by it outside functions.
_shlib_in_toplevel_script () {
    case $- in
        *i* )
            return 1
            ;;
    esac
    [ -f "$0" ] || return 1
    if [ "x$BASH_VERSION" != x ]; then
        # In eval, as the syntax is not supported by sh (dash)
        eval '
            local func
            # FUNCNAME lists "source" for each file being sourced
            # (korp-lib.sh, loadlibs.sh, base.sh) and "main" for the
            # top level of the script; any other name is a function,
            # in which "$@" would be its arguments, not the script'"'"'s
            for func in "${FUNCNAME[@]:1}"; do
                case $func in
                    source | main )
                        ;;
                    * )
                        return 1
                        ;;
                esac
            done
            [ "${BASH_SOURCE[${#BASH_SOURCE[@]} - 1]}" = "$0" ]'
    fi
}

if [ "x$shlib_no_sigpipe_reset" = x ] && _shlib_sigpipe_ignored &&
       [ "x$_SHLIB_SIGPIPE_RESET" != "x$$" ] && _shlib_in_toplevel_script &&
       command -v perl > /dev/null &&
       _shlib_shell=$(readlink /proc/$$/exe) && [ "x$_shlib_shell" != x ]
then
    # Pass the shell options that may have been specified on the
    # command line
    _shlib_shell_opts=
    for _shlib_opt in e u v x; do
        case $- in
            *$_shlib_opt* )
                _shlib_shell_opts="$_shlib_shell_opts -$_shlib_opt"
                ;;
        esac
    done
    _SHLIB_SIGPIPE_RESET=$$
    export _SHLIB_SIGPIPE_RESET
    exec perl -e '$SIG{PIPE} = "DEFAULT"; exec { $ARGV[0] } @ARGV;
                  die "Cannot execute $ARGV[0]: $!\n"' \
         "$_shlib_shell" $_shlib_shell_opts "$0" "$@"
fi
unset _SHLIB_SIGPIPE_RESET

# Directory for temporary files
tmpdir=

# First try the values of environment variables; use the first whose
# value is set and the directory is writable, regardless of the free
# space.
tmpdir_vars="
    $LOCAL_SCRATCH
    $TMPDIR
    $TEMPDIR
    $TMP
    $TEMP
"
for tmpdir_cand in $tmpdir_vars; do
    if [ "$tmpdir_cand" != "" ] && [ -w $tmpdir_cand ]; then
        tmpdir=$tmpdir_cand
        break
    fi
done

# If none of the above was available, choose the one of those listed
# below with most free space.
# FIXME: This does not always work well, as e.g. $TMPDIR is chosen if
# it is defined even if it is very small (as by default in Puhti
# compute nodes). We now rely on the user to set TMPDIR appropriately
# in such cases. But would we be able to do any better as a filesystem
# with more space might be much slower?
if [ "x$tmpdir" = "x" ]; then
    default_tmpdirs=${default_tmpdirs:-"
			 /tmp
			 /var/tmp
			 .
			 $HOME/tmp
			 $HOME
		      "}
    tmpdir_cands=
    # Find the directories that are writable
    for tmpdir_cand in $default_tmpdirs; do
	if [ -w $tmpdir_cand ]; then
	    tmpdir_cands="$tmpdir_cands $tmpdir_cand"
	fi
    done
    # Find the directory with the most free space: first find the
    # number of the dir in $tmpdir_cands, then choose the dir with
    # that number. Note that this does not take any quotas into
    # account; could it?
    tmpdir_num=$(
	df $tmpdir_cands |
	tail -n+2 |
	cat -n |
	awk '{print $1 "\t" $5}' |
	sort -s -k2,2nr |
	head -1 |
	cut -d"$tab" -f1
    )
    tmpdir=$(echo $tmpdir_cands | cut -d' ' -f$tmpdir_num)
fi

# Private temporary directory for this run (mode 700, so other users
# cannot read the temporary files or create files with the same
# names), removed at exit by cleanup in shlib/cleanup.sh. $tmp_prefix
# is the prefix of temporary file names in it. If the directory
# cannot be created, exit with an error: falling back to predictable
# file names in a shared $tmpdir would be unsafe, and writing files
# there would probably fail anyway.
_shlib_tmpdir=$(mktemp -d "$tmpdir/$progname.XXXXXXXX" 2> /dev/null)
if [ "x$_shlib_tmpdir" = x ]; then
    # shlib/msgs.sh (error) is not necessarily loaded yet
    echo "$progname: Cannot create a temporary directory in $tmpdir" >&2
    exit 1
fi
tmp_prefix=$_shlib_tmpdir/tmp


# Load shlib/cleanup.sh, so that the temporary directory is removed
# at exit even if the script does not require it explicitly
shlib_required_libs="cleanup"
. $_shlibdir/loadlibs.sh
