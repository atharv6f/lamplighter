// A chat whose message waits for its model to download. A model can be
// picked as soon as its download starts, so the first message may come long
// before the model does, and the chat says what it waits for.

import LinkRecords
import Words

/// The model a chat waits for.
public struct ModelWait: Sendable, Equatable {
    /// Its name.
    public let name: RecordText
    /// How much of it is here.
    let progress: AppWords
    /// How much is here, and what happens then.
    public var words: AppWords { "\(progress). You'll get a reply when it's done." }
}

/// What the chat waits for. None once a run of it is at work, and while it
/// waits for anything else.
func modelWait(
    _ session: Session, working: [Working], models: ModelListReturns, downloads: [ModelDownload]
) -> ModelWait? {
    guard standsStill(session, working: working) else { return nil }
    // The backup never takes over what is kept on this Mac by itself.
    let asked = session.keptHere ? [models.main] : [models.main, models.backup]
    let names = asked.compactMap(\.self)
    let coming = downloads.first { download in
        download.state != .failed && download.model.map(names.contains) == true
    }
    return coming.map { download in
        ModelWait(
            name: RecordText(download.label),
            progress: modelProgressWords(done: download.doneBytes, of: download.sizeBytes))
    }
}

/// Whether the chat has a run, and nothing the app knows of keeps it.
private func standsStill(_ session: Session, working: [Working]) -> Bool {
    session.state == .working && session.held == nil && session.signInWait == nil
        && !working.contains { $0.session == session.id }
}

extension Source {
    /// The model one of its chats waits for.
    public func modelWait(of chat: SessionId) -> ModelWait? {
        // Asked first: the downloads change each second, and a page that read
        // them would be worked out again each time, in a chat that waits for
        // none too.
        guard let session = store.sessions[chat],
            standsStill(session, working: store.status?.working ?? []),
            let models = modelSources(of: chat)?.models,
            let coming = loader.state(Calls.modelDownloads, ModelDownloadsParams()).answer
        else { return nil }
        return Core.modelWait(
            session, working: store.status?.working ?? [], models: models,
            downloads: coming.downloads)
    }
}

/// The words over the note.
public enum ModelWaitWords {
    /// Before the model's name.
    public static let downloading: AppWords = "Downloading "
}
