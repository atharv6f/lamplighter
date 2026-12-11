// The port for new ids. No code in the core makes a random id by itself, so a
// test knows each id in advance.

/// Makes new ids.
///
/// What a caller can rely on: each id is text that is not empty, and no two ids
/// one source gives are the same.
public protocol IdSource: Sendable {
    /// Gives a new id.
    func newId() -> String
}
