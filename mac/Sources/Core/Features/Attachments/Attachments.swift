// The images and files beside a draft. Each goes to the service as soon as
// the owner adds it, so it is opened while the owner still types, and the
// message only names it. What the owner then sees is what the service read.

import Foundation
import LinkRecords
import Observation
import Ports

/// A file the owner pasted, dropped or picked, as this Mac read it.
public struct PickedFile: Sendable, Equatable {
    /// The file's name. Nil for a pasted image, which has none.
    public let name: String?
    /// What its bytes are.
    public let kind: AttachmentKind
    /// The file's bytes, or nil when this Mac could not read them, as for a
    /// folder.
    public let data: Data?

    /// Makes the file from what was read of it.
    public init(name: String?, kind: AttachmentKind, data: Data?) {
        self.name = name
        self.kind = kind
        self.data = data
    }
}

/// The two ways the service takes what is added to a message.
public enum AttachmentKind: Sendable, Equatable {
    /// A picture, which the model sees.
    case image
    /// Any other file, which the service reads the text of.
    case file

    /// The most of them one message holds.
    var most: Int {
        switch self {
        case .image: Limits.messageImages
        case .file: Limits.messageFiles
        }
    }
}

/// An image or a file beside a draft.
public struct Attachment: Sendable, Equatable, Identifiable {
    /// The id its pieces went under.
    public let id: String
    /// The file's name, if it has one.
    public let name: RecordText?
    /// Whether it is an image or a file.
    public let kind: AttachmentKind
    /// Where it is.
    public internal(set) var state: AttachmentState

    /// The image, once the service opened it.
    public var image: MessageImage? {
        if case .image(let image) = state { image } else { nil }
    }

    /// The file, once the service read it.
    public var file: MessageFile? {
        if case .file(let file) = state { file } else { nil }
    }

    /// Whether it can go with a message.
    var isReady: Bool { image != nil || file != nil }
}

/// Where an attachment is.
public enum AttachmentState: Sendable, Equatable {
    /// On its way to the service, or being opened there.
    case adding
    /// The service opened it as an image.
    case image(MessageImage)
    /// The service read it as a file.
    case file(MessageFile)
    /// It did not come through, with the service's words when it said why.
    case failed(MarkedText?)
}

/// The ids by which a message names its images, or nil for none.
func imageIds(of attachments: [Attachment]) -> [String]? {
    named(attachments.compactMap { $0.image?.blob.id })
}

/// The ids by which a message names its files, or nil for none.
func fileIds(of attachments: [Attachment]) -> [String]? {
    named(attachments.compactMap { $0.file?.blob.id })
}

private func named(_ ids: [String]) -> [String]? {
    ids.isEmpty ? nil : ids
}

/// What is beside one draft.
@MainActor @Observable public final class Attachments {
    /// The images and files, in the order they were added.
    public private(set) var all: [Attachment] = []
    /// The kind of which more were added last than one message may hold, so
    /// some were left out.
    public private(set) var tooMany: AttachmentKind?

    @ObservationIgnored private let client: LinkClient
    @ObservationIgnored private let ids: any IdSource

    /// Nothing yet, for a draft sent through this client.
    init(client: LinkClient, ids: any IdSource) {
        self.client = client
        self.ids = ids
    }

    /// Whether the service takes images and files.
    public var offered: Bool {
        guard let facts = client.store.facts else { return false }
        return facts.offers(Calls.imageAdd.row.capability)
            && facts.offers(Calls.fileAdd.row.capability)
    }

    /// Whether each is ready to go with a message. True with none.
    public var allReady: Bool {
        all.allSatisfy(\.isReady)
    }

    /// The first that did not come through, for the line under them.
    public var firstFailed: Attachment? {
        all.first { if case .failed = $0.state { true } else { false } }
    }

    /// The owner added these. Returns once each is ready or failed.
    public func add(_ files: [PickedFile]) async {
        tooMany = nil
        var taken: [(upload: String, file: PickedFile)] = []
        for file in files {
            guard all.count(where: { $0.kind == file.kind }) < file.kind.most else {
                tooMany = file.kind
                continue
            }
            let added = Attachment(
                id: ids.newId(), name: file.name.map { RecordText($0) }, kind: file.kind,
                state: .adding)
            all.append(added)
            taken.append((added.id, file))
        }
        await withTaskGroup { group in
            for (upload, file) in taken {
                group.addTask { await self.send(file, as: upload) }
            }
        }
    }

    /// The owner took one out.
    public func remove(_ id: Attachment.ID) {
        all.removeAll { $0.id == id }
        tooMany = nil
    }

    /// Gives what it holds to a message on its way, and holds none.
    func take() -> [Attachment] {
        defer { all = [] }
        tooMany = nil
        return all
    }

    /// Holds those of a message that was not saved again.
    func putBack(_ back: [Attachment]) {
        all = back
    }

    private func send(_ file: PickedFile, as upload: String) async {
        let end = await sent(file, as: upload)
        guard let place = all.firstIndex(where: { $0.id == upload }) else { return }
        all[place].state = end
    }

    /// Sends the pieces in order. It stops when the owner takes the file out,
    /// and the service drops what it held of it by itself.
    private func sent(_ file: PickedFile, as upload: String) async -> AttachmentState {
        guard let data = file.data else { return .failed(nil) }
        var offset = 0
        repeat {
            let piece = Piece(
                upload: upload, size: data.count, offset: offset,
                base64: data.dropFirst(offset).prefix(Limits.attachmentPieceBytes)
                    .base64EncodedString())
            let answer =
                switch file.kind {
                case .image: await add(imagePiece: piece)
                case .file: await add(filePiece: piece, named: file.name ?? "")
                }
            switch answer {
            case .ended(let state): return state
            case .received(let bytes):
                guard bytes > offset else { return .failed(nil) }
                offset = bytes
            }
        } while offset < data.count && all.contains(where: { $0.id == upload })
        return .failed(nil)
    }

    private func add(imagePiece piece: Piece) async -> PieceAnswer {
        let params = ImageAddParams(
            upload: piece.upload, size: piece.size, offset: piece.offset, base64: piece.base64)
        return pieceAnswer(await client.read(Calls.imageAdd, params, apply: { _ in })) {
            $0.image.map(AttachmentState.image)
        } received: {
            $0.received
        }
    }

    private func add(filePiece piece: Piece, named name: String) async -> PieceAnswer {
        let params = FileAddParams(
            upload: piece.upload, name: name, size: piece.size, offset: piece.offset,
            base64: piece.base64)
        return pieceAnswer(await client.read(Calls.fileAdd, params, apply: { _ in })) {
            $0.file.map(AttachmentState.file)
        } received: {
            $0.received
        }
    }
}

/// One piece of a file, as both of the service's calls take it.
private struct Piece {
    let upload: String
    let size: Int
    let offset: Int
    let base64: String
}

/// What came of sending a piece.
private enum PieceAnswer {
    /// The service holds this many bytes, and waits for the next piece.
    case received(Int)
    /// That was the last, or it went no further.
    case ended(AttachmentState)
}

/// Reads the service's answer to a piece: how far it is, or how it ended.
private func pieceAnswer<Returns>(
    _ answer: CallAnswer<Returns>, opened: (Returns) -> AttachmentState?,
    received: (Returns) -> Int
) -> PieceAnswer {
    switch answer {
    case .answered(let answer): opened(answer).map(PieceAnswer.ended) ?? .received(received(answer))
    case .refused(let refusal): .ended(.failed(refusal.message))
    case .noAnswer, .notDecoded, .notLinked: .ended(.failed(nil))
    }
}
