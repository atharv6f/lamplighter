// The images beside a draft. Each goes to the service as soon as the owner
// adds it, so it is opened while the owner still types, and the message only
// names it. What the owner then sees is the image the model will be given.

import Foundation
import LinkRecords
import Observation
import Ports

/// An image the owner pasted, dropped or picked, as this Mac read it.
public struct ImageFile: Sendable, Equatable {
    /// The file's name. Nil for a pasted image, which has none.
    public let name: String?
    /// The file's bytes.
    public let data: Data

    /// Makes the file from its name and its bytes.
    public init(name: String?, data: Data) {
        self.name = name
        self.data = data
    }
}

/// An image beside a draft.
public struct AddedImage: Sendable, Equatable, Identifiable {
    /// The id its pieces went under.
    public let id: String
    /// The file's name, if it has one.
    public let name: RecordText?
    /// Where it is.
    public internal(set) var state: AddedImageState

    /// The image, once the service opened it.
    public var image: MessageImage? {
        if case .ready(let image) = state { image } else { nil }
    }
}

/// Where an image beside a draft is.
public enum AddedImageState: Sendable, Equatable {
    /// On its way to the service, or being opened there.
    case adding
    /// The service opened it.
    case ready(MessageImage)
    /// It did not come through, with the service's words when it said why.
    case failed(MarkedText?)
}

/// The ids by which a message names its images, or nil for none.
func imageIds(of images: [AddedImage]) -> [String]? {
    let ids = images.compactMap { $0.image?.blob.id }
    return ids.isEmpty ? nil : ids
}

/// The images beside one draft.
@MainActor @Observable public final class AddedImages {
    /// The images, in the order they were added.
    public private(set) var images: [AddedImage] = []
    /// The last ones added were more than one message may hold, so some were
    /// left out.
    public private(set) var someLeftOut = false

    @ObservationIgnored private let client: LinkClient
    @ObservationIgnored private let ids: any IdSource

    /// No images yet, for a draft sent through this client.
    init(client: LinkClient, ids: any IdSource) {
        self.client = client
        self.ids = ids
    }

    /// Whether the service takes images.
    public var offered: Bool {
        client.store.facts?.offers(Calls.imageAdd.row.capability) == true
    }

    /// Whether every image is ready to go with a message. True with none.
    public var allReady: Bool {
        images.allSatisfy { $0.image != nil }
    }

    /// The first image that did not come through, for the line under them.
    public var firstFailed: AddedImage? {
        images.first { if case .failed = $0.state { true } else { false } }
    }

    /// The owner added these files. Returns once each is ready or failed.
    public func add(_ files: [ImageFile]) async {
        let room = Limits.messageImages - images.count
        someLeftOut = files.count > room
        let taken = files.prefix(max(room, 0)).map { file in
            let name = file.name.map { RecordText($0) }
            return (image: AddedImage(id: ids.newId(), name: name, state: .adding), file: file)
        }
        images += taken.map(\.image)
        await withTaskGroup { group in
            for (image, file) in taken {
                group.addTask { await self.send(file.data, as: image.id) }
            }
        }
    }

    /// The owner took an image out.
    public func remove(_ id: AddedImage.ID) {
        images.removeAll { $0.id == id }
        someLeftOut = false
    }

    /// Gives the images to a message on its way, and holds none.
    func take() -> [AddedImage] {
        defer { images = [] }
        someLeftOut = false
        return images
    }

    /// Holds the images of a message that was not saved again.
    func putBack(_ back: [AddedImage]) {
        images = back
    }

    private func send(_ data: Data, as upload: String) async {
        let end = await sent(data, as: upload)
        guard let place = images.firstIndex(where: { $0.id == upload }) else { return }
        images[place].state = end
    }

    /// Sends the pieces in order. It stops when the owner takes the image
    /// out, and the service drops what it held of it by itself.
    private func sent(_ data: Data, as upload: String) async -> AddedImageState {
        var offset = 0
        repeat {
            let piece = data.dropFirst(offset).prefix(Limits.imagePieceBytes)
            let params = ImageAddParams(
                upload: upload, size: data.count, offset: offset,
                base64: piece.base64EncodedString())
            switch await client.read(Calls.imageAdd, params, apply: { _ in }) {
            case .answered(let answer):
                if let image = answer.image { return .ready(image) }
                guard answer.received > offset else { return .failed(nil) }
                offset = answer.received
            case .refused(let refusal):
                return .failed(refusal.message)
            case .noAnswer, .notDecoded, .notLinked:
                return .failed(nil)
            }
        } while offset < data.count && images.contains(where: { $0.id == upload })
        return .failed(nil)
    }
}
