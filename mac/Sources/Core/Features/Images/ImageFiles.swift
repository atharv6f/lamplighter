// The files of a chat's images, read through `record.blob` and held for a
// while, so scrolling back to a message does not read its images again. A
// message's other files are read each time the owner opens one.

import Foundation
import LinkRecords

/// One source's image files, and the way to its other files.
@MainActor public final class ImageFiles {
    private let client: LinkClient
    /// The most bytes of files held at once.
    private let mostHeld: Int
    private var held: [String: Data] = [:]
    /// The ids of the files held, the one read first at the start.
    private var order: [String] = []

    /// Holds no file yet.
    init(client: LinkClient, mostHeld: Int = Limits.imageBytesHeld) {
        self.client = client
        self.mostHeld = mostHeld
    }

    /// The image's file, or nil when it can't be read.
    public func data(of image: MessageImage) async -> Data? {
        if let data = held[image.blob.id] { return data }
        guard let data = await read(image.blob) else { return nil }
        hold(data, as: image.blob.id)
        return data
    }

    /// The file as it was added, or nil when it can't be read. It is not
    /// held: one alone may be as large as all the images held.
    public func data(of file: MessageFile) async -> Data? {
        await read(file.blob)
    }

    private func hold(_ data: Data, as id: String) {
        // Two views of one image may both have read it.
        guard held.updateValue(data, forKey: id) == nil else { return }
        order.append(id)
        var total = held.values.reduce(0) { $0 + $1.count }
        while total > mostHeld, let first = order.first, first != id {
            order.removeFirst()
            total -= held.removeValue(forKey: first)?.count ?? 0
        }
    }

    private func read(_ blob: BlobRef) async -> Data? {
        var data = Data()
        var offset: Int? = 0
        while let start = offset {
            let answer = await client.read(
                // Asked for, since a text file would come as its words.
                Calls.recordBlob, RecordBlobParams(blob: blob, offset: start, asBase64: true)
            ) { _ in }
            guard case .answered(let piece) = answer, let coded = piece.base64,
                let bytes = Data(base64Encoded: coded)
            else { return nil }
            data += bytes
            if let next = piece.nextOffset, next <= start { return nil }
            offset = piece.nextOffset
        }
        return data
    }
}
