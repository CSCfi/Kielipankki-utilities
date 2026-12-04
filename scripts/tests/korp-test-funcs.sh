# -*- mode: sh; -*-

# korp-test-funcs.sh: Shell functions for scripttestlib tests of
# scripts processing a Korp corpus built with korp-make
#
# Source in a test command line with ". korp-test-funcs.sh" (found on
# $PATH, which contains scripts/tests in the tests). The test directory
# should contain the input VRT file in.vrt for build_corpus.
#
# Sourcing also writes a fake MySQL client fakemysql that always fails
# to the current directory and sets KORP_MYSQL_BIN to it, so that the
# tests never access a real Korp database.


# Use a fake MySQL client that always fails
printf '#! /bin/sh\necho "fake mysql: no database" >&2\nexit 1\n' \
    > fakemysql &&
chmod +x fakemysql
export KORP_MYSQL_BIN=$PWD/fakemysql

# build_corpus
#
# Build corpus testcorp from in.vrt under corpora/ in the current
# directory with korp-make, regardless of an inherited CORPUS_REGISTRY
build_corpus () {
    CORPUS_REGISTRY= korp-make -c "$PWD/corpora" --no-package \
        --no-logging --quiet --no-wordpicture --no-lemgrams \
        testcorp in.vrt
}

# rel
#
# Replace $PWD with "." in stdin, to show paths under the test
# directory relative to it
rel () {
    sed -e "s|$PWD|.|g"
}
