// What a past question or a sampled run is about, from the store: a job's name,
// a chat's name, or its first words. The answers give ids; the store, which
// the stream keeps current, names them.

import LinkRecords
import Words

/// What a card or a row is about, as its title.
public enum SubjectName: Sendable, Equatable {
    /// A name the service gave: a job's, a chat's.
    case record(RecordText)
    /// A chat with no name yet: the start of its first message.
    case firstWords(MarkedText)
    /// The app's own words.
    case words(AppWords)
}

/// The store, asked what an id is.
@MainActor struct SubjectNames {
    let store: Store

    /// A job's name; otherwise the chat's name, or its first words
    /// while it has none.
    func title(job: JobId?, session: SessionId?) -> SubjectName {
        if let job { return .record(jobsName(job)) }
        guard let session = session.flatMap({ store.sessions[$0] }) else {
            return .words(LookingBackWords.unnamed)
        }
        if let name = session.name { return .record(RecordText(name)) }
        // A run that answers under a job's result is a chat's, in the job's chat.
        if let job = session.job { return .record(jobsName(job.job)) }
        if let words = session.firstWords { return .firstWords(words) }
        return .words(LookingBackWords.unnamed)
    }
}
