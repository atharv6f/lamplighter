// Whether a change, or a piece of the evidence for one, passed, as every
// page of the area marks it.

/// Whether a piece of evidence, or a change, passed.
public enum SkillsVerdict: Sendable, Equatable {
    /// It passed, or was kept.
    case passed
    /// It failed, or was rejected.
    case failed
    /// Not decided, or not clear.
    case unclear
}
