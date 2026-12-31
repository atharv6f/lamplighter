// The one line under what was added to a draft, when something about it needs
// the owner, most often before the message can go.

import LinkRecords
import Words

/// What the line says.
public enum AttachmentsNote: Sendable, Equatable {
    /// One did not come through: what it is, its file's name when it has one,
    /// and the service's words when it said why.
    case notAdded(AttachmentKind, name: RecordText?, why: MarkedText?)
    /// No model that may answer sees images. It names the one that would,
    /// says where that runs, and what it misses.
    case unseen(model: RecordText, onThisMac: Bool, what: Missed)
    /// More of a kind were added than one message may hold.
    case tooMany(AttachmentKind)

    /// Whether the message waits until the owner did something about it.
    public var holdsMessage: Bool {
        switch self {
        case .notAdded, .unseen(_, _, what: .images), .unseen(_, _, what: .wholeFile): true
        case .unseen(_, _, what: .somePages), .tooMany: false
        }
    }
}

/// What a model that sees no images misses of a message.
public enum Missed: Sendable, Equatable {
    /// Its images.
    case images
    /// A PDF of scans, of which it could read nothing.
    case wholeFile
    /// Some pages of a PDF whose other pages have text.
    case somePages
}

/// The line for what is beside a draft, or nil when all is well. `answering`
/// are the models that may answer, the first choice first; none while they
/// are read.
@MainActor public func attachmentsNote(_ added: Attachments, answering: [Model])
    -> AttachmentsNote?
{
    if let failed = added.firstFailed, case .failed(let why) = failed.state {
        return .notAdded(failed.kind, name: failed.name, why: why)
    }
    // A model an older service says nothing of is taken to see.
    if let what = needsSight(added.all), let first = answering.first,
        answering.allSatisfy({ $0.images == false })
    {
        return .unseen(model: modelShown(first), onThisMac: first.onThisMac, what: what)
    }
    return added.tooMany.map(AttachmentsNote.tooMany)
}

/// What of these only a model that sees can take, the most pressing first.
private func needsSight(_ attachments: [Attachment]) -> Missed? {
    if attachments.contains(where: { $0.kind == .image }) { return .images }
    let withScans = attachments.compactMap(\.file).filter { $0.pictures > 0 }
    if withScans.contains(where: isAllScans) { return .wholeFile }
    return withScans.isEmpty ? nil : .somePages
}

/// Whether every page is a picture. Of a long scan only the first pages go
/// as pictures, as many as a message may have images.
private func isAllScans(_ file: MessageFile) -> Bool {
    file.pictures == min(file.pages ?? 0, Limits.messageImages)
}

/// The models that may answer the next message of a chat, in the order the
/// service tries them. A message with an image goes to the first that sees.
/// `own` is the model the owner set for the chat, by its name.
/// `isKept` says that the chat is kept on this Mac.
func modelsAnswering(own: String?, isKept: Bool, _ models: ModelListReturns) -> [Model] {
    // A paid model never takes over by itself from one on this Mac.
    let first = models.models.first { $0.name == own } ?? models.mainModel
    let staysHere = isKept || first?.onThisMac == true
    let usable = models.models.filter { !staysHere || $0.onThisMac }
    let main = models.routes["default"] ?? []
    var route = (staysHere ? models.routes["private"] : nil) ?? main
    if let own, usable.contains(where: { $0.name == own }) {
        // It takes the main model's place, also on this Mac, and the
        // backups stay behind it. One that can't answer here is passed over.
        route = [own] + main.dropFirst().filter { $0 != own }
    }
    return route.compactMap { name in usable.first { $0.name == name } }
}

extension Source {
    /// The models that may answer the next message of a chat with this model
    /// of its own, or none. None while they are read.
    public func modelsAnswering(own: String?, isKept: Bool = false) -> [Model] {
        guard case .loaded(let models) = loader.state(Calls.modelList, ModelListParams())
        else { return [] }
        return Core.modelsAnswering(own: own, isKept: isKept, models)
    }
}

/// The words of adding images and files to a message, and of its files.
public enum AttachmentWords {
    /// The control that adds one.
    public static let add: AppWords = "Add files"
    /// One on its way.
    public static let adding: AppWords = "Adding"
    /// On one beside a draft.
    public static let remove: AppWords = "Remove"
    /// Over the composer while one is dragged above the chat.
    public static let drop: AppWords = "Drop to add"
    /// The link to the settings' models, after a line about the model.
    public static let changeModel: AppWords = "Change model"
    /// After a file's name, when the file could not be loaded to show it.
    public static let notRead: AppWords = "Can't load file"

    /// One that did not come through, when nothing said why.
    public static func notAdded(_ kind: AttachmentKind) -> AppWords {
        switch kind {
        case .image: "Can't open image"
        case .file: "Can't open file"
        }
    }

    /// After the model's name: what it misses.
    public static func misses(_ what: Missed) -> AppWords {
        switch what {
        case .images: " can't see images"
        case .wholeFile, .somePages: " can't read scanned pages"
        }
    }

    /// When more were added than a message can have.
    public static func tooMany(_ kind: AttachmentKind) -> AppWords {
        switch kind {
        case .image: "A message can have \(countWords(Limits.messageImages)) images"
        case .file: "A message can have \(countWords(Limits.messageFiles)) files"
        }
    }

    /// What a file is: "PDF, 12 pages", "Excel", "Word" or "Text".
    public static func kind(of file: MessageFile) -> AppWords {
        switch (file.fileKind, file.pages) {
        case (.pdf, 1): "PDF, 1 page"
        case (.pdf, let pages?): "PDF, \(countWords(pages)) pages"
        case (.pdf, nil): "PDF"
        case (.workbook, _): "Excel"
        case (.word, _): "Word"
        default: "Text"
        }
    }
}
