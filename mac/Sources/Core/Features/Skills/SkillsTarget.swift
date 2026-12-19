// What a change is to, as an owner page names it. Owner pages never show a
// name from the code, so a tool is named by its plain name and a setting's
// key is read as words; a skill keeps its own name, which the owner or
// Lamplighter chose, and a file keeps its path.

import LinkRecords

/// What a part of a version is, named for an owner page: a tool by its
/// plain name, anything else by the record's own text. A settings part is a
/// file, so its path stays as it came.
func skillsPartTarget(_ target: String, surface: Surface) -> PlainName {
    surface == .toolDescription ? ToolNames.name(target) : .named(RecordText(target))
}

/// What a suggested change is to, named for an owner page. A change to a
/// setting names the setting's key, "loop.max_steps", which is read as
/// "Loop max steps".
func skillsCandidateTarget(_ target: String, surface: Surface) -> PlainName {
    surface == .settings
        ? .named(RecordText(ToolNames.readable(target)))
        : skillsPartTarget(target, surface: surface)
}
