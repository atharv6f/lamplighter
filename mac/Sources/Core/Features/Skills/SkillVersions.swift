// The texts a skill had before: when each was put in use and who wrote it, and
// what going back to one would change in the text in use now.

import LinkRecords
import Words

/// When the text was put in use: "November 23 at 9:00 AM".
public func skillVersionTime(_ version: SkillVersion, zone: DrawingZone) -> AppWords {
    dayAndWholeMonth(version.savedAt.date, in: zone) + " at "
        + clockTime(version.savedAt.date, in: zone)
}

/// The text in use with what going back would change in it: its lines that
/// would go marked removed, and those that would come back marked added.
public func skillVersionLines(_ version: SkillVersion, inUse: MarkedText) -> [SkillsLine] {
    skillsChangedLines(from: inUse, to: version.text)
}
