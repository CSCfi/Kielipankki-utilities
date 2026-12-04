# -*- coding: utf-8 -*-

# shlib/vrt.sh
#
# Library functions for Bourne shell scripts: functions for VRT files
#
# NOTE: Some functions require Bash. Some functions use "local", which
# is not POSIX but supported by dash, ash.


# Load shlib components for the functions used
shlib_required_libs="file msgs"
. $_shlibdir/loadlibs.sh


# Public functions

# vrt_get_token_count [vrt_file ...]
#
# Print the number of tokens in the VRT input vrt_file. vrt_file may
# be compressed. If vrt_file is not specified, read from stdin.
vrt_get_token_count () {
    comprcat "$@" |
    grep -E -cv '^($|<)'
}

# vrt_get_struct_count struct [vrt_file ...]
#
# Print the number of structures struct in the VRT input vrt_file.
# vrt_file may be compressed. If vrt_file is not specified, read from
# stdin.
vrt_get_struct_count () {
    local struct
    struct=$1
    shift
    comprcat "$@" |
    grep -c "^<$struct "
}


# vrt_get_posattr_names [vrt_file]
#
# Print the positional attribute names in the first positional
# attributes comment of vrt_file on a single line, separated by single
# spaces (also if separated by other or more whitespace in the
# comment). vrt_file may be compressed. If vrt_file is not specified,
# read from stdin. If the input does not contain a positional
# attributes comment before the first token line, print nothing.
vrt_get_posattr_names () {
    local prog='
        if (/^<!--\s*(?:\#vrt\spositional-attributes|Positional\ attributes):
              \s*(.*?)\s*-->/x) {
            ($names = $1) =~ s/\s+/ /g;
            print "$names\n";
            exit;
        } elsif (/^[^<]/) {
            exit;
        }'
    # Let Perl read a readable uncompressed file directly instead of
    # via comprcat and a pipe: as Perl exits at the first comment or
    # token line, the writer to the pipe would get SIGPIPE, or if
    # SIGPIPE is ignored, output "Broken pipe" errors (on a file larger
    # than the pipe buffer).
    if [ $# = 1 ] && [ -r "$1" ] && file_is_uncompressed "$1"; then
        perl -ne "$prog" "$1"
    else
        comprcat "$@" |
            perl -ne "$prog"
    fi
}

# vrt_get_posattr_count [vrt_file]
#
# Print the number of positional attributes (including the word form)
# in vrt_file, based on its first token line. vrt_file may be
# compressed. If vrt_file is not specified, read from stdin. If the
# input does not contain a positional attributes comment, print
# nothing.
vrt_get_posattr_count () {
    comprcat "$@" |
	awk -F"$tab" '/^[^<]/ { print NF; exit }'
}

# vrt_make_posattr_comment posattr_names
#
# Output a positional attributes comment with posattr_names as the
# attribute names.
vrt_make_posattr_comment () {
    safe_echo "<!-- #vrt positional-attributes: $1 -->"
}

# vrt_replace_posattr_names posattr_names [vrt_file]
#
# Output the input VRT with the positional attributes comment replaced
# with a comment listing posattr_names as the attribute names. The
# validity of posattr_names is not checked in any way. If vrt_file is
# not specified, read from stdin. If the input VRT has no positional
# attributes comment, add one at the beginning. All positional
# attributes comments in the input are removed, even if they differ
# from each other. (grep -a keeps lines with invalid UTF-8 or NUL
# bytes, which GNU grep would otherwise omit as binary data.)
vrt_replace_posattr_names () {
    vrt_make_posattr_comment "$1"
    shift
    comprcat "$@" |
        grep -avE '^<!--\s*(#vrt\spositional-attributes|Positional attributes):'
}


# vrt_decode_special_chars [--xml-entities | --no-xml-entities]
#
# Decode the special characters encoded in the Korp corpora of the
# Language Bank of Finland in stdin and write to stdout. If
# --no-xml-entities is specified, keep < and > literally (e.g., for
# database data) instead of encoding them as &lt; and &gt; (for VRT)
# and also decode possible &lt;, &gt;, &amp;, &quot; and &apos in the
# input;. --xml-entities is the default.
#
# Despite the name of the function, it can be used to decode CWB data
# (attribute values) in addition to VRT.
#
# With --xml-entities (the default), this is somewhat faster than
# using vrt-convert-chars.py --decode.
vrt_decode_special_chars () {
    local perl_subst
    perl_subst=$_perl_decode_special_chars_xml
    if [ "x$1" = "x--no-xml-entities" ]; then
	perl_subst=$_perl_decode_special_chars_literal
    elif [ "x$1" != x ] && [ "x$1" != "x--xml-entities" ]; then
	lib_error "vrt_decode_special_chars: Invalid option or argument: $1"
    fi
    perl -CSD -pe "$perl_subst"
}


# set_xml_char_entity_map mapping
#
# Use mapping as the XML character entity map. mapping has lines in
# the format "source target" where source is the Perl regular
# expression to substitute with target. Spaces and quotation marks
# should be expressed via character codes.
set_xml_char_entity_map () {
    xml_char_entity_map=$1
    _initialize_perl_substs
}

# set_special_char_map mapping
#
# Use mapping as the encoded special characters map. mapping has lines
# in the format "source target" where source is the Perl regular
# expression to substitute with target. Spaces and quotation marks
# should be expressed via character codes.
set_special_char_map () {
    special_char_map=$1
    _initialize_perl_substs
}


# Private functions

# _convert_mapping_to_perl_substs [mapping]
#
# Output Perl code to substitute strings based on mapping, which has
# lines in the format "source target" where source is the Perl regular
# expression to substitute with target. Spaces and quotation marks
# should be expressed via character codes. If mapping is not specified
# as an argument, it is read from stdin.
_convert_mapping_to_perl_substs () {
    local get_mapping
    if [ "x$1" != x ]; then
	get_mapping="printf %s \"$1\""
    else
	get_mapping=cat
    fi
    eval "$get_mapping" |
	perl -pe 's!(\S+)\s+(\S+)!s,$1,$2,g;!g'
}

# _initialize_perl_substs
#
# Initialize the variables containing Perl substitutions for XML
# character entities and encoded special characters:
# - _perl_subst_xml_entities: substitute XML character entities with
#    the corresponding literal characters
# - _perl_decode_special_chars_xml: decode encoded special characters;
#    output &lt; and &gt; for < and >
# - _perl_decode_special_chars_literal: decode encoded special
#    characters; output < and > literally and also convert other XML
#    character entities to literal characters
_initialize_perl_substs () {
    if [ "x$xml_char_entity_map" != x ]; then
	_perl_subst_xml_entities=$(
	    _convert_mapping_to_perl_substs "$xml_char_entity_map")
    fi
    if [ "x$special_char_map" != x ]; then
	_perl_decode_special_chars_xml=$(
	    _convert_mapping_to_perl_substs "$special_char_map")
	_perl_decode_special_chars_literal=$(
	    {
		printf %s "$special_char_map" |
		    perl -CSD -pe "$_perl_subst_xml_entities"
		# Also convert possible &lt; and &gt; in the input
		# even if not encoded as special characters
		echo "$xml_char_entity_map"
	    } |
		_convert_mapping_to_perl_substs
					  )
    fi
}


# Initialize variables

# XML character entities to decode
set_xml_char_entity_map '
    &lt; <
    &gt; >
    &amp; &
    &quot; \x22
    &apos; \x27
'

# Special characters to decode
set_special_char_map '
    \x{007f} \x20
    \x{0080} /
    \x{0081} &lt;
    \x{0082} &gt;
    \x{0083} |
'
