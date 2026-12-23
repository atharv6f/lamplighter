// Reading an image the owner pasted, dropped or picked, as a file the
// service can open. The service opens it behind a wall and keeps nothing of
// it but the picture. This Mac only turns a kind the service does not take,
// such as an iPhone's photo, into a JPEG first.

import AppKit
import Core
import Design
import Foundation
import ImageIO
import UniformTypeIdentifiers

/// The kinds the service opens as they are.
private let sentAsTheyAre: [UTType] = [.png, .jpeg, .webP, .gif]

/// The most bytes of a file read here: one more than the service takes, so
/// it is the service that says a file is too large.
private let mostBytesRead = 50_000_001

/// How a screen's composer takes a pasted image.
@MainActor func imagePaste(into images: AddedImages) -> ComposerImagePaste {
    ComposerImagePaste(holdsImage: holdsImage) { board in
        let files = imageFiles(on: board)
        let data = files.isEmpty ? pictureData(on: board) : nil
        Task {
            var read = await readImages(files)
            if let data { read.append(ImageFile(name: nil, data: servable(data))) }
            await images.add(read)
        }
    }
}

/// Whether what was copied is an image. Copied cells or styled words often
/// bring a picture of themselves beside their text, and the text is meant.
@MainActor func holdsImage(_ board: NSPasteboard) -> Bool {
    if !imageFiles(on: board).isEmpty { return true }
    return board.string(forType: .string) == nil && pictureData(on: board) != nil
}

/// The image files copied in Finder.
@MainActor private func imageFiles(on board: NSPasteboard) -> [URL] {
    let found = board.readObjects(
        forClasses: [NSURL.self],
        options: [
            .urlReadingFileURLsOnly: true,
            .urlReadingContentsConformToTypes: [UTType.image.identifier],
        ])
    return (found as? [URL]) ?? []
}

/// The picture copied, such as a screenshot.
@MainActor private func pictureData(on board: NSPasteboard) -> Data? {
    let kinds = sentAsTheyAre + [.heic, .tiff]
    return kinds.lazy.compactMap { board.data(forType: .init($0.identifier)) }.first
}

/// Reads the files, away from the screen's own work. One that cannot be read
/// comes empty, and the service then says it is no image.
@concurrent func readImages(_ files: [URL]) async -> [ImageFile] {
    files.map { file in
        // A handle opens files only, never an address on the network.
        let data = try? FileHandle(forReadingFrom: file).read(upToCount: mostBytesRead)
        return ImageFile(name: file.lastPathComponent, data: servable(data ?? Data()))
    }
}

/// Reads what was dropped on a chat, in its order.
@MainActor func readImages(_ dropped: [NSItemProvider]) async -> [ImageFile] {
    var files: [ImageFile] = []
    for item in dropped {
        guard let kind = item.registeredContentTypes(conformingTo: .image).first else { continue }
        let data = await withCheckedContinuation { read in
            _ = item.loadDataRepresentation(for: kind) { data, _ in read.resume(returning: data) }
        }
        files.append(ImageFile(name: item.suggestedName, data: servable(data ?? Data())))
    }
    return files
}

/// The bytes as the service can open them: as they are for a kind it takes,
/// or as a JPEG of the first picture in them. Bytes that hold no picture stay
/// as they are, and the service says so.
nonisolated func servable(_ data: Data) -> Data {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
        let kind = CGImageSourceGetType(source) as String?,
        !sentAsTheyAre.contains(where: { $0.identifier == kind }),
        // A picture with see-through parts, such as a TIFF's, keeps them.
        case let made = NSMutableData(),
        let writer = CGImageDestinationCreateWithData(
            made, (kind == UTType.tiff.identifier ? UTType.png : .jpeg).identifier as CFString, 1,
            nil)
    else { return data }
    let options = [kCGImageDestinationLossyCompressionQuality: 0.95] as CFDictionary
    // It brings the turn a phone saves beside its photo.
    CGImageDestinationAddImageFromSource(writer, source, 0, options)
    return CGImageDestinationFinalize(writer) ? made as Data : data
}
