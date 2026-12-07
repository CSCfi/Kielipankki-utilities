# Creating a Korp package
Encoding VRT data into the CWB database format and creating a Korp package for the corpus can be done with a single command: **korp-make**. On [CSC’s computing environment](https://urn.fi/urn:nbn:fi:lb-2026090301) it is generally available as /projappl/clarin/Kielipankki-utilities/scripts/korp-make, so with the above PATH, you can access it simply as “korp-make”. The script can also be found in GitHub [Kielipankki-utilities/scripts](https://github.com/CSCfi/Kielipankki-utilities/tree/master/scripts).

The command should be run from your HOME directory on CSC’s computing environment in the respective corpus folder. In this corpus folder it is recommended to have a folder ‘scripts’ containing your (HRT) conversion scripts and a readme about the conversion process (give the date of conversion as well as version numbers of vrt-tools, parser and FiNER). Furthermore, in the corpus folder you should have a readme about the corpus (you can find the according information from METASHARE) and a configuration file named **korp-make-CORPUS.conf”**, where CORPUS is an abbreviation of the corpus name (short name).

The basic content of the **korp-make-CORPUS.conf”** is just the path to your conversion scripts' folder:

    script-dir = $HOME/'corpusname'/scripts/
   
For licensed data the content of the corpus.conf could be:

    script-dir = $HOME/'corpusname'/scripts/
    licence-type = ACA
    lbr-id = 201407301 

The licence-type can be either ACA or RES. The libr-id is usually the URN of the META-SHARE article for the corpus.


For NER-tagged data, korp-make adds named-entity structures `ne` (maximal names) and `ne1`, `ne2`, … (nested names) with their attributes, based on the positional attributes `nertag2` and/or `nertags2/` (nested names only from the latter) output by **vrt-finnish-nertag** (see [docs: NER-tagging](howto_nertagging.md)). The structures are added to the VRT data before encoding it, so the VRT files in the corpus package also contain them. If you do not wish to add them, give korp-make the option `--no-name-attributes` or specify `no-name-attributes = 1` in the korp-make configuration file. If the input already contains `ne` structures (for example, from an earlier run of **vrt-add-ne**), korp-make stops with an error by default: to replace them with new ones, give korp-make the option `--existing-ne-structures=replace` (or specify `existing-ne-structures = replace` in the configuration file); to keep them, use `--no-name-attributes`. The structures that korp-make itself added on a previous run are replaced when it reuses the VRT file of that run. The Korp corpus configuration will also have to be adjusted for the NER attributes.

If the positional attributes are named `nertag`, `nertags/` and `nerbio` (as instructed in older versions of [docs: NER-tagging](howto_nertagging.md)) but contain NER tags in the format output by **vrt-finnish-nertag**, korp-make renames them to `nertag2`, `nertags2/` and `nerbio2` and warns about it.

NOTE: Adding name attributes from the older positional attribute `nertag` (separately from the VRT data) is deprecated and will be removed: korp-make warns if it does that.


The input to korp-make is a zip file containing the parsed (sometimes also NER-tagged) and validated VRT data with correctly named and ordered positional attributes.

An example command for running korp-make:

	$ ../Kielipankki-utilities/vrt-tools/game --job korpmake --log log/korpmake -C 2 --GiB 16 --hours 2 --scratch=10 --small korp-make --config-file=korp-make-nlfcl.conf --readme-file=readme_about_classics_library.txt nlfcl_fi /scratch/clarin/dieckman/nlfcl/vrt-ne/nlfcl_fi.zip


Here the command is running with 'game'; 2 cores, 16 GiB memory and two hours of time, on the 'small' partition of CSC’s computing environment. 

The korp-id for the corpus (here: nlfcl_fi) should be derived from the short name of the corpus, which is given in the metadata article. It can consist of lower-case letters and underscores.

If korp-make has to be re-run on the same corpus, add option `--force` to the above mentioned command, after 'korp-make' (this will overwrite all existing data created by korp-make earlier).

The script korp-make creates a corpus package under `/scratch/clarin/korp/corpora/pkgs/'corpus_id'/` and it writes a log file to `/scratch/clarin/korp/corpora/log/`on CSC’s computing environment.

The corpus package has to be installed on the Korp server. If you do not have access rights to the Korp server, ask someone with the rights to do that.

The corpus will not be visible in Korp yet. The next step is to add a corpus configuration to Korp. For instructions on how to add a corpus configuration to Korp, see [docs: how to add a corpus configuration to Korp](howto_korp_configuration.md). 

