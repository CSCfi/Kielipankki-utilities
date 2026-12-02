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
