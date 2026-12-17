// The start "New skill": the home page's composer in a chat whose first
// message says what Lamplighter should learn. Lamplighter writes the skill in
// that chat and asks before it saves it, so the start sends a plain first
// message and does no work of its own with the new chat.

/// The start "New skill".
public enum SkillsStart {
    /// The name the home page knows the start by.
    public static let name = "skills.new"
}
