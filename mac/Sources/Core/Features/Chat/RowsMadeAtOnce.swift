// Which of a chat's rows its page makes at once, and which it makes only as
// they come near the window. Each row that is made costs the Mac a little
// on every frame of a scroll, wherever the row is, so a chat of thousands
// made whole scrolls slowly. The newest rows are still made at once: a
// reply comes in under them, and the page follows it to the end, which a
// stack that makes its rows late never settled on.

extension ChatState {
    /// How many of the newest rows are made at once. More than any window
    /// shows, so the page opens on rows that are all made.
    public static let newestMadeAtOnce = 100

    /// The first row the page makes at once; every row after it is made at
    /// once too, and every row before it only near the window. It is the
    /// hundredth row from the end, or the row a stretch found when that
    /// comes earlier: the page scrolls to a part inside the found row, which
    /// is there only once the row is made. Nil when there are no rows.
    public func firstRowMadeAtOnce(word: String?) -> String? {
        var first = max(0, rows.count - Self.newestMadeAtOnce)
        if let found = foundRow(word: word), let at = rows.firstIndex(where: { $0.id == found }) {
            first = min(first, at)
        }
        return rows.indices.contains(first) ? rows[first].id : nil
    }
}
