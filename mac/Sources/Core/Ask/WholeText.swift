// The whole of a cut text, read piece by piece. A card shows what will run,
// be saved or be sent whole before it takes the press that confirms it.

import LinkRecords

/// Reads the whole of a cut text through `record.blob` and gives it, with its
/// unseen ranges counted from its start. Nil when the text has no whole, the
/// service does not list the read, a piece fails or is not text, or the
/// pieces do not move on.
@MainActor func readWhole(_ cut: MarkedText, client: LinkClient) async -> MarkedText? {
    guard let blob = cut.whole, client.store.facts?.offers(Calls.recordBlob.row.capability) == true
    else { return nil }
    var text = ""
    var codePoints = 0
    var unseen: [Unseen] = []
    var offset = 0
    while true {
        let answer = await client.read(
            Calls.recordBlob, RecordBlobParams(blob: blob, offset: offset)
        ) { _ in }
        guard case .answered(let piece) = answer, let part = piece.text else { return nil }
        // Each piece's marks count from the piece's own start.
        unseen += part.unseen.map {
            Unseen(start: $0.start + codePoints, end: $0.end + codePoints, name: $0.name)
        }
        text += part.text
        codePoints += part.text.unicodeScalars.count
        guard let next = piece.nextOffset else { break }
        guard next > offset else { return nil }
        offset = next
    }
    return MarkedText(text: text, source: cut.source, unseen: unseen, cut: false)
}
