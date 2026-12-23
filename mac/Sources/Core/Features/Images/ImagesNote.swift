// The one line under a draft's images, when something about them needs the
// owner before the message can go.

import LinkRecords
import Words

/// What the line says.
public enum ImagesNote: Sendable, Equatable {
    /// An image did not come through: its file's name when it has one, and
    /// the service's words when it said why.
    case notAdded(name: RecordText?, why: MarkedText?)
    /// No model that may answer sees images. It names the one that would, and
    /// says where that runs.
    case unseen(model: RecordText, onThisMac: Bool)
    /// More were added than one message may hold.
    case tooMany

    /// Whether the message waits until the owner did something about it.
    public var holdsMessage: Bool {
        self != .tooMany
    }
}

/// The line for a draft's images, or nil when all is well. `answering` are the
/// models that may answer, the first choice first; none while they are read.
@MainActor public func imagesNote(_ added: AddedImages, answering: [Model]) -> ImagesNote? {
    if let failed = added.firstFailed, case .failed(let why) = failed.state {
        return .notAdded(name: failed.name, why: why)
    }
    guard !added.images.isEmpty else { return nil }
    // A model an older service says nothing of is taken to see.
    if let first = answering.first, answering.allSatisfy({ $0.images == false }) {
        return .unseen(model: modelShown(first), onThisMac: first.onThisMac)
    }
    return added.someLeftOut ? .tooMany : nil
}

/// The models that may answer the next message of a chat, in the order the
/// service tries them. A message with an image goes to the first that sees.
/// `own` is the model the owner set for the chat, by its name.
func modelsAnswering(own: String?, isPrivate: Bool, _ models: ModelListReturns) -> [Model] {
    // Only a model on this Mac answers a private chat.
    let usable = models.models.filter { !isPrivate || $0.onThisMac }
    let main = models.routes["default"] ?? []
    var route = (isPrivate ? models.routes["private"] : nil) ?? main
    if let own, usable.contains(where: { $0.name == own }) {
        // It takes the main model's place, in a private chat too, and the
        // backups stay behind it. One that can't answer here is passed over.
        route = [own] + main.dropFirst().filter { $0 != own }
    }
    return route.compactMap { name in usable.first { $0.name == name } }
}

extension Source {
    /// The models that may answer the next message of one of its chats, or of
    /// a chat not started yet. None while they are read.
    public func modelsAnswering(_ chat: SessionId?, isPrivate: Bool) -> [Model] {
        guard case .loaded(let models) = loader.state(Calls.modelList, ModelListParams())
        else { return [] }
        let own = chat.flatMap { store.sessions[$0]?.model }
        return Core.modelsAnswering(own: own, isPrivate: isPrivate, models)
    }
}

/// The words of images in a chat.
public enum ImageWords {
    /// The control that adds an image.
    public static let add: AppWords = "Add image"
    /// An image on its way.
    public static let adding: AppWords = "Adding image"
    /// On an image beside a draft.
    public static let remove: AppWords = "Remove image"
    /// Over the composer while an image is dragged above the chat.
    public static let drop: AppWords = "Drop to add"
    /// An image that did not come through, when nothing said why.
    public static let notAdded: AppWords = "Can't open image"
    /// After the model's name.
    public static let cannotSee: AppWords = " can't see images"
    /// The link to the settings' models, after that line.
    public static let changeModel: AppWords = "Change model"
    /// When more images were added than a message can have.
    public static let tooMany: AppWords =
        "A message can have \(countWords(Limits.messageImages)) images"
    /// Opens an image in a chat.
    public static let open: AppWords = "Open image"
    /// An image in a chat that could not be loaded.
    public static let notRead: AppWords = "Can't load image"
    /// Copies the open image.
    public static let copy: AppWords = "Copy"
    /// Saves the open image to a file.
    public static let save: AppWords = "Save"
    /// Closes the open image.
    public static let close: AppWords = "Close"
    /// Goes to the image before the open one.
    public static let previous: AppWords = "Previous image"
    /// Goes to the image after the open one.
    public static let next: AppWords = "Next image"

    /// Which of a message's images is open: "2 of 3", or "Image" for one.
    public static func place(_ index: Int, of count: Int) -> AppWords {
        count > 1 ? "\(countWords(index + 1)) of \(countWords(count))" : "Image"
    }
}
