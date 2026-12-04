# -*- coding: utf-8 -*-

# shlib/file.sh
#
# Generic library functions for Bourne shell scripts: file processing
#
# NOTE: Some functions require Bash. Some functions use "local", which
# is not POSIX but supported by dash, ash.


# Load shlib components for the functions used
shlib_required_libs="msgs"
. $_shlibdir/loadlibs.sh


find_existing_dir () {
    _test=$1
    _file=$2
    shift 2
    for dir in "$@"; do
	if [ $_test $dir/$_file ]; then
	    echo $dir
	    break
	fi
    done
}

# find_dir_with_file file dir [dir ...]
#
# Find a directory under one of dir containing file. The printed
# directory is the first one found by find. Follows symbolic links.
find_dir_with_file () {
    local file path
    file=$1
    shift
    # -quit stops at the first match
    path=$(find -L "$@" -name "$file" -print -quit 2> /dev/null)
    if [ "$path" != "" ]; then
        echo "${path%/*}"
    fi
}

find_filegroup () {
    filegroup=
    for grp in $@; do
	if groups 2> /dev/null | grep -qw $grp; then
	    filegroup=$grp
	    break
	fi
    done
    if [ "x$filegroup" = x ]; then
	filegroup=`groups 2> /dev/null | cut -d' ' -f1`
    fi
}

find_prog () {
    # If --no-path is specified, do not try to find the program on
    # $PATH but only in argument directories. Otherwise, try to find
    # the program on $PATH at the position marked with "@" in the
    # argument directory list, or if the arguments do not contain a
    # "@", after any argument directories.
    if [ "x$1" = "x--no-path" ]; then
	shift
    else
	set -- "$@" @
    fi
    _prog=$1
    shift
    for _dir in "$@"; do
	if [ "$_dir" = @ ]; then
	    _path=`which "$_prog" 2> /dev/null`
	    if [ "x$_path" != "x" ]; then
		echo "$_path"
		return 0
	    fi
	elif [ -x "$_dir/$_prog" ]; then
	    echo "$_dir/$_prog"
	    return 0
	fi
    done
    return 1
}

test_file () {
    _test=$1
    _file=$2
    _not_found_cmd=$3
    shift 3
    if [ $_test "$_file" ]; then
	return 0
    else
	$_not_found_cmd "$@"
	return 1
    fi
}


ensure_perms () {
    chgrp -R $filegroup "$@" 2> /dev/null
    chmod -R $fileperms "$@" 2> /dev/null
    return 0
}

# mkdir_perms dir [dir ...]
#
# Create the directories dir and ensure that they have the desired
# permissions ($filegroup and $fileperms). The permissions of existing
# directories dir and their contents are also set. The missing parent
# directories created for dir get the group $filegroup and read,
# write and search permissions for the user and the group, but the
# permissions for others are left as set by the umask, so that
# a restrictive umask can keep a new directory tree private, as when
# creating a new corpus root for a restricted corpus. Return a non-zero
# exit code if creating a directory fails; failures to set the group
# or permissions are ignored.
mkdir_perms () {
    local dir parent
    for dir in "$@"; do
        # The missing parent directories, before creating them, as the
        # positional parameters, as sh has no arrays (the for loop
        # has already expanded its list)
        parent=$dir
        set --
        while parent=$(dirname "$parent") && [ ! -e "$parent" ]; do
            set -- "$@" "$parent"
        done
        mkdir -p "$dir" || return
        ensure_perms "$dir"
        if [ $# -gt 0 ]; then
            chgrp $filegroup "$@" 2> /dev/null
            chmod ug+rwX "$@" 2> /dev/null
        fi
    done
}


# _init_compress_info compress_ext_map [...]
#
# Initialize global variables compress_progs, compress_exts,
# compress_prog_$ext and compress_ext_$prog based on compress_ext_map.
# compress_ext_map is a space-separated list of pairs prog:exts where
# prog is compression program name and exts the associated filename
# extensions (without the leading "."), separated by commas.
# (Alternatively, each pair can be a separate argument.)
#
# For each prog:exts, if prog can be run, it is appended to
# compress_progs, each ext in exts is appended to compress_exts,
# compress_ext_$prog is set to the first ext in exts and
# compress_prog_$ext to prog.
_init_compress_info () {
    local compress_ext_map item prog exts ext isfirst
    compress_ext_map=$*
    compress_progs=
    compress_exts=
    for item in $compress_ext_map; do
        prog=${item%:*}
        if which $prog > /dev/null 2>&1; then
            compress_progs="$compress_progs $prog"
            isfirst=1
            for ext in $(strsplit "," "${item#*:}"); do
                compress_exts="$compress_exts $ext"
                eval "compress_prog_$ext=\$prog"
                if [ "$isfirst" = "1" ]; then
                    eval "compress_ext_$prog=\$ext"
                    isfirst=
                fi
            done
        fi
    done
    # Use echo to remove the leading space
    compress_progs=$(echo $compress_progs)
    compress_exts=$(echo $compress_exts)
}


# comprcat [--tar-args tar_args] [--files filespec] [file ...]
#
# Output file(s) given as arguments, decompressing compressed files or
# tar or zip archives. If no file is specified (or the first argument
# is empty), output standard input. If --tar-args is specified, pass
# tar_args to tar. If --files is specified, extract only files
# matching filespec (possibly with wildcards) from a tar or zip
# archive.
#
# Add a missing final newline to each archive member and, if more than
# one file is specified, to each file, so that the last line of a file
# is not joined with the first line of the next one.
#
# Return the exit code of the first file whose output failed (for
# example, a corrupt compressed file), but output the remaining files.
# Stop if the reader has exited (SIGPIPE, exit code 141).
comprcat () {
    local tar_args filespec fname ext status retval add_newline \
          members member
    if [ "x$1" = "x--tar-args" ]; then
	tar_args=$2
	shift 2
    fi
    if [ "x$1" = "x--files" ]; then
        # The pattern is kept quoted when passed to tar and unzip, so
        # that the shell does not expand it
	filespec=$2
	shift 2
    fi
    if [ "x$1" = x ]; then
	cat
    else
        retval=0
        add_newline=
        if [ $# -gt 1 ]; then
            add_newline=1
        fi
	for fname in "$@"; do
	    if [ ! -r "$fname" ]; then
		error "Unable to read input file: $fname"
	    fi
	    case "$fname" in
		*.tar | *.tar.?z* | *.tar.z?* | *.t?z* | *.tz?* )
                    # GNU tar runs the command for each member; the
                    # program is passed in the environment. The member
                    # command stops tar with SIGTERM if the reader has
                    # exited, so wait for tar in a subshell whose
                    # stderr (but not that of tar) is discarded, so
                    # that the shell does not print "Terminated". (tar
                    # is executed in an inner subshell, as dash would
                    # print the message with the redirections of tar
                    # in effect.)
                    (
                        (
                            export _comprcat_tar_member_prog
                            exec tar -xaf "$fname" \
                                 --to-command="$_comprcat_tar_member_cmd" \
                                 $tar_args \
                                 ${filespec:+--wildcards "$filespec"} \
                                 2>&3 3>&-
                        )
                        exit $?
                    ) 3>&2 2> /dev/null
                    status=$?
                    if [ $status = 143 ]; then
                        status=141
                    fi
                    (exit $status)
		    ;;
		*.zip )
                    # Output each member (listed one per line, skipping
                    # directories) separately to add a missing newline
                    members=$(unzip -Z1 "$fname" ${filespec:+"$filespec"})
                    status=$?
                    while [ $status = 0 ] && read -r member; do
                        case $member in
                            "" | */ )
                                ;;
                            * )
                                _comprcat_add_newline \
                                    unzip -p "$fname" "$member" ||
                                    status=$?
                                ;;
                        esac
                    done <<EOF
$members
EOF
                    (exit $status)
		    ;;
		* )
                    ext=${fname##*.}
                    if word_in $ext "$compress_exts"; then
                        # Assume that the compression programs support
                        # options -d -c to decompress to stdout
                        if [ "x$add_newline" != x ]; then
                            eval "_comprcat_add_newline \
                                      \$compress_prog_$ext -d -c \"\$fname\""
                        else
                            eval "\$compress_prog_$ext -d -c \"\$fname\""
                        fi
                    else
		        cat "$fname" &&
                            if [ "x$add_newline" != x ] &&
                                   [ -s "$fname" ] &&
                                   [ "$(tail -c1 "$fname" | wc -l)" = 0 ]
                            then
                                echo
                            fi
                    fi
		    ;;
	    esac
            status=$?
            if [ $retval = 0 ]; then
                retval=$status
            fi
            if [ $status = 141 ]; then
                break
            fi
	done
        return $retval
    fi
}

# The Perl program run by tar in comprcat for each member of a tar
# archive: copy the member from stdin to stdout, adding a missing
# final newline. GNU tar ignores SIGPIPE, also in the command, so a
# sed or cat in its place would print "Broken pipe" errors and tar
# would read the rest of the archive if the reader of the output had
# exited. Instead, on EPIPE, stop tar (the parent process, as the
# command is run with exec) silently with SIGTERM.
_comprcat_tar_member_prog='
    sub write_out {
        my ($data) = @_;
        while (length($data)) {
            my $count = syswrite(STDOUT, $data);
            if (! defined($count)) {
                if ($!{EPIPE}) {
                    kill("TERM", getppid());
                    exit(141);
                }
                die "comprcat: Cannot write output: $!\n";
            }
            substr($data, 0, $count) = "";
        }
    }
    $last = "\n";
    while ($count = sysread(STDIN, $buf, 65536)) {
        write_out($buf);
        $last = substr($buf, -1);
    }
    defined($count)
        or die "comprcat: Cannot read tar archive member: $!\n";
    write_out("\n") if ($last ne "\n");'
_comprcat_tar_member_cmd='exec perl -e "$_comprcat_tar_member_prog"'

# file_is_uncompressed file
#
# Return true if comprcat would output file as is, judging from its
# name: if it is not a tar or zip archive or compressed with a program
# in $compress_progs.
file_is_uncompressed () {
    case "$1" in
	*.tar | *.tar.?z* | *.tar.z?* | *.t?z* | *.tz?* | *.zip )
            return 1
            ;;
    esac
    ! word_in "${1##*.}" "$compress_exts"
}

# _comprcat_add_newline cmd [arg ...]
#
# Run cmd with args, adding a missing final newline to its output, and
# return the exit code of cmd. As sh has no PIPESTATUS, the exit code
# is passed via file descriptor 3 to a command substitution, and the
# output of the pipeline via descriptor 4 to the standard output.
_comprcat_add_newline () {
    local status
    {
        status=$(
            {
                { "$@" 3>&- 4>&-; echo $? >&3; } |
                    LC_ALL=C sed -e '$a\' >&4 4>&-
            } 3>&1
        )
    } 4>&1
    return $status
}


# test_compr_file [-test] file_basename
#
# Return the result of [ -test file ] for the file_basename, or if
# that is false, try file_basename suffixed with a compressed filename
# extension in $compress_exts. If they all return false, return false.
# The default test is -e.
test_compr_file () {
    local test basename compr_exts ext
    test=-e
    if [ "x$2" != x ]; then
	test=$1
	shift
    fi
    basename=$1
    [ $test "$basename" ] && return 0
    for ext in $compress_exts; do
	[ $test "$basename.$ext" ] && return 0
    done
    return 1
}


# get_compress compress default [none]
#
# Output the compression program for compress. If compress is "none",
# output the value of none if specified, otherwise "none". If compress
# is unknown or unavailable, output default. compress may include
# options, in which case its first word is tested as the compression
# program but whole compress is output if the program is recognized.
#
# The recognized compression programs are listed in $compress_progs,
# initialized in _init_compress_info.
get_compress () {
    local compress prog default none retval
    compress=$1
    prog=$(nth_arg 1 $compress)
    default=$2
    none=none
    if [ "x$3" != x ]; then
        none=$3
    fi
    retval=0
    if [ "x$compress" = "xnone" ]; then
        compress=$none
    elif ! word_in $prog "$compress_progs"; then
        warn "Unknown or unavailable compression program $prog; using $default"
        compress=$default
        retval=1
    fi
    echo "$compress"
    return $retval
}


# get_compress_ext compress
#
# Output the extension for compression program compress. compress may
# contain options. Errors are not checked.
get_compress_ext () {
    local compress
    compress=$(nth_arg 1 $1)
    echo $(eval "echo \$compress_ext_$compress")
}


# get_tar_compress_opt filename
#
# Output a GNU tar compression option for working with tar file named
# filename; nothing if the file is not compressed (or the compression
# extension is not recognized).
get_tar_compress_opt () {
    local fname ext compress
    fname=$1
    ext=${fname##*.}
    compress=$(eval "echo \$compress_prog_$ext")
    if [ "x$compress" = x ]; then
        ext=${ext#t}
        compress=$(eval "echo \$compress_prog_$ext")
    fi
    if [ "x$compress" != x ]; then
        safe_echo "--$compress"
    fi
}


calc_gib () {
    awk 'BEGIN { printf "%0.3f", '$1' / 1024 / 1024 / 1024 }'
}

get_filesize () {
    ls -l "$1" | awk '{print $5}'
}

# replace_file [--backup backup_file] old_file new_file
#
# Safely replace old_file with new_file. If --backup is specified,
# rename old_file as backup_file.
#
# TODO: Allow numbered backups
replace_file () {
    local oldfile newfile bakfile backup
    backup=
    if [ "x$1" = "x--backup" ]; then
	backup=1
	bakfile=$2
	shift 2
    fi
    oldfile=$1
    newfile=$2
    if [ "x$bakfile" = x ]; then
	bakfile=$oldfile.old
    fi
    if [ ! -r "$oldfile" ]; then
	error "Cannot read file: $oldfile"
    fi
    {
	mv -f "$oldfile" "$bakfile" &&
	mv -f "$newfile" "$oldfile"
    }
    if [ "$?" = 0 ]; then
	if [ "x$backup" = x ]; then
	    rm "$bakfile"
	fi
    else
	# If the old file was removed, replace it with the backup file
	if [ ! -e "$oldfile" ] && [ -e "$bakfile" ]; then
	    mv -f "$bakfile" "$oldfile"
	fi
	error "Could not replace file $oldfile with $newfile"
    fi
}


# file_newer file1 file2 [...]
#
# Return true (0) if file1 is newer than file2 or any other of the
# files specified as arguments, or if the other files do not exist.
# (If file1 does not exist, return 1.) Return 2 if fewer than 2
# arguments were given.
file_newer () {
    local file1 file
    file1=$1
    shift
    if [ "$1" = "" ]; then
        return 2
    fi
    for file in "$@"; do
        if [ ! "$file1" -nt "$file" ]; then
            return 1
        fi
    done
    return 0
}


# newest_file file [...]
#
# Output the argument filename that has the most recent modification
# time; nothing if the arguments do not match any files.
newest_file () {
    ls -t "$@" 2> /dev/null |
        head -1
}


# Initialize variables

# Compression programs and the associated filename extensions
_init_compress_info \
    gzip:gz bzip2:bz2,bz xz:xz lzip:lz lzma:lzma lzop:lzop zstd:zst

# File permissions used by ensure_perms
fileperms=ug+rwX,o+rX

find_filegroup $default_filegroups
