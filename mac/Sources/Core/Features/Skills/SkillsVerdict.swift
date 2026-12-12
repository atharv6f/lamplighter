// Whether a change, or a piece of the evidence for one, passed, and the
// gate's counts of the tasks it changed, as every page of the area says
// them.

import Words

/// Whether a piece of evidence, or a change, passed.
public enum SkillsVerdict: Sendable, Equatable {
    /// It passed, or was kept.
    case passed
    /// It failed, or was rejected.
    case failed
    /// Not decided, or not clear.
    case unclear
}

/// "4 tasks better, none worse, 14 the same".
func skillsUpDownSame(up: Int, down: Int, same: Int) -> AppWords {
    let better: AppWords =
        switch up {
        case 0: "No task better"
        case 1: "1 task better"
        default: countWords(up) + " tasks better"
        }
    let worse: AppWords = down == 0 ? "none worse" : countWords(down) + " worse"
    let unchanged: AppWords = same == 0 ? "none the same" : countWords(same) + " the same"
    return better + ", " + worse + ", " + unchanged
}
