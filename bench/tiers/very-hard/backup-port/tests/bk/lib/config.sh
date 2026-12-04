# Reads the config file: the sources, the destination, the excludes and
# how many snapshots to keep.

sources=()
excludes=()
dest=
keep_daily=7
keep_weekly=4
keep_monthly=12

# Prints TEXT without the white space at either end.
trim() {
  local text=$1
  text=${text#"${text%%[![:space:]]*}"}
  text=${text%"${text##*[![:space:]]}"}
  printf '%s' "$text"
}

# Each line is blank, a comment starting with #, or KEY = VALUE.
read_config() {
  local file=$1 line key value number=0
  [[ -f $file ]] || die "config not found: $file" 2
  while IFS= read -r line || [[ -n $line ]]; do
    number=$((number + 1))
    line=$(trim "$line")
    [[ -z $line || $line == '#'* ]] && continue
    [[ $line == *=* ]] || die "config line $number: no '='" 2
    key=$(trim "${line%%=*}")
    value=$(trim "${line#*=}")
    case $key in
      source) sources+=("$value") ;;
      dest) dest=$value ;;
      exclude) excludes+=("$value") ;;
      keep_daily | keep_weekly | keep_monthly)
        [[ $value =~ ^[0-9]{1,6}$ ]] || die "config line $number: $key is not a whole number" 2
        printf -v "$key" '%d' "$((10#$value))"
        ;;
      *) die "config line $number: unknown key '$key'" 2 ;;
    esac
  done <"$file"
  check_config
}

# Each source is a folder, kept in a snapshot under its own last name, so
# two sources cannot share one, and none can be named like the manifest.
check_config() {
  local i source name
  local -A named=()
  [[ -n $dest ]] || die "config has no dest" 2
  [[ ${#sources[@]} -gt 0 ]] || die "config has no source" 2
  for i in "${!sources[@]}"; do
    source=${sources[i]}
    while [[ $source == */ && $source != / ]]; do
      source=${source%/}
    done
    [[ -d $source ]] || die "source not found: ${sources[i]}" 2
    name=${source##*/}
    [[ $name != MANIFEST ]] || die "a source cannot be named MANIFEST" 2
    [[ -z ${named[$name]:-} ]] || die "two sources named $name" 2
    named[$name]=1
    sources[i]=$source
  done
}
