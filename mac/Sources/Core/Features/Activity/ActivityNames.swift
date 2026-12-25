// What a past question or a sampled run is about, from the store: a job's name,
// a chat's name, or its first words. The answers give ids; the store, which
// the stream keeps current, names them.

import LinkRecords
import Words

/// What a card or a row is about, as its title.
public enum ActivityName: Sendable, Equatable {
    /// A name the service gave: a job's, a chat's.
    case record(RecordText)
    /// A chat with no name yet: the start of its first message.
    case firstWords(MarkedText)
    /// The app's own words.
    case words(AppWords)
}

/// The store, asked what an id is.
@MainActor struct ActivityNames {
    let store: Store

    /// A job's id is its name; otherwise the chat's name, or its first words
    /// while it has none.
    func title(job: JobId?, session: SessionId?) -> ActivityName {
        if let job { return .record(RecordText(job.rawValue)) }
        guard let session = session.flatMap({ store.sessions[$0] }) else {
            return .words(ActivityWords.unnamed)
        }
        if let name = session.name { return .record(RecordText(name)) }
        if let words = session.firstWords { return .firstWords(words) }
        return .words(ActivityWords.unnamed)
    }
}
