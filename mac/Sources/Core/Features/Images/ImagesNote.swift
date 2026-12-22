// The one line under a draft's images, when something about them needs the
// owner before the message can go.

import LinkRecords
import Words

/// What the line says.
public enum ImagesNote: Sendable, Equatable {
    /// An image did not come through, with the service's words when it said
    /// why.
    case notAdded(MarkedText?)
    /// The model that would answer can't see images, by its name.
    case unseen(model: RecordText)
    /// More were added than one message may hold.
    case tooMany

    /// Whether the message waits until the owner did something about it.
    public var holdsMessage: Bool {
        self != .tooMany
    }
}

/// The line for a draft's images, or nil when all is well. `models` are the
/// ones in the settings, nil while they are read. A private chat is answered
/// by one on this Mac.
@MainActor public func imagesNote(
    _ added: AddedImages, models: [Model]?, isPrivate: Bool
) -> ImagesNote? {
    guard !added.images.isEmpty else { return nil }
    if case .failed(let why)? = added.firstFailed?.state { return .notAdded(why) }
    let answering = (models ?? []).filter { !isPrivate || $0.onThisMac }
    // A model an older service says nothing of is taken to see.
    if let first = answering.first, answering.allSatisfy({ $0.images == false }) {
        return .unseen(model: RecordText(first.label ?? first.name))
    }
    return added.someLeftOut ? .tooMany : nil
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
