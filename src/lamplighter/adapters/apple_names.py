"""People's names found by the finder that comes with macOS. A NameFinder."""

import json
from collections.abc import Sequence
from typing import cast

from lamplighter.adapters.own_process import run_own
from lamplighter.ports import Failure

_SOURCE = "NameFinder/apple"
_SECONDS = 8
# The finder reads sentences, and misses a name that stands alone or in a
# list. So each run is put in a sentence that expects a person. Of 24 made-up
# names it then knew 20, and it took 3 of 40 other runs for a person. With
# "{} called me and said she was late." it knew 23, and took 17 of the 40.
_SENTENCE = "My neighbour {} is a doctor."
# The finder is part of macOS, in its NaturalLanguage framework. macOS's own
# `osascript` can call it, so nothing is installed and nothing is compiled.
# A letter outside ASCII is written as `\u00e9`, since `osascript` picks how
# it writes one from the settings of whoever starts it.
_SCRIPT = r"""
ObjC.import("Foundation");
ObjC.import("NaturalLanguage");

function peopleIn(sentence) {
  const text = $(sentence);
  const tagger = $.NLTagger.alloc.initWithTagSchemes($([$.NLTagSchemeNameType]));
  tagger.string = text;
  const options =
    $.NLTaggerOmitWhitespace | $.NLTaggerOmitPunctuation | $.NLTaggerJoinNames;
  // Filled by the call. `osascript` crashes on a `Ref()` here.
  const ranges = $();
  const tags = tagger.tagsInRangeUnitSchemeOptionsTokenRanges(
    $.NSMakeRange(0, text.length), $.NLTokenUnitWord, $.NLTagSchemeNameType,
    options, ranges);
  const people = [];
  for (let at = 0; at < tags.count; at++) {
    if (tags.objectAtIndex(at).isEqual($.NLTagPersonalName)) {
      const range = ranges.objectAtIndex(at).rangeValue;
      people.push(text.substringWithRange(range).js);
    }
  }
  return people;
}

function run() {
  const input = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
  const text = $.NSString.alloc.initWithDataEncoding(input, $.NSUTF8StringEncoding);
  const people = JSON.parse(text.js).flatMap(peopleIn);
  return JSON.stringify(people).replace(/[^\x00-\x7f]/g, (unit) =>
    "\\u" + unit.charCodeAt(0).toString(16).padStart(4, "0"));
}
"""
_OSASCRIPT = ("/usr/bin/osascript", "-l", "JavaScript", "-e", _SCRIPT)


class AppleNameFinder:
    """Asks macOS's name finder, in a program of its own. Satisfies NameFinder.

    `program` is for tests only: one that takes the sentences and gives the
    names as `osascript` does.
    """

    def __init__(self, program: Sequence[str] = _OSASCRIPT) -> None:
        """Keep the program to run."""
        self._program = program

    async def people_in(self, runs: Sequence[str]) -> tuple[str, ...] | Failure:
        """Give the names, from one start of the program for all the runs.

        They go on its standard input: other programs can read the
        arguments of any program that runs.
        """
        sentences = [_SENTENCE.format(run) for run in runs]
        ended = await run_own(
            self._program,
            {},
            _SECONDS,
            "macOS's name finder",
            source=_SOURCE,
            stdin=json.dumps(sentences).encode(),
        )
        if isinstance(ended, Failure):
            return ended
        if ended.code != 0:
            return _unavailable(f"it exited with {ended.code}")
        try:
            return tuple(cast(list[str], json.loads(ended.out)))
        except ValueError:
            return _unavailable("its answer could not be read")


def _unavailable(why: str) -> Failure:
    # What the program wrote may hold a run's words, so it is left out.
    message = f"macOS's name finder failed: {why}."
    return Failure("unavailable", "none", message, _SOURCE)
