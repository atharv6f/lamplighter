// Reading what the owner pasted, dropped or picked, as a file the service
// can open. The service opens it behind a wall. This Mac only tells a picture
// from any other file, and turns a kind of picture the service does not take,
// such as an iPhone's photo, into a JPEG first.

import AppKit
import Core
import Design
import Foundation
import ImageIO
import UniformTypeIdentifiers

/// The kinds of picture the service opens as they are.
private let sentAsTheyAre: [UTType] = [.png, .jpeg, .webP, .gif]

/// The most bytes of a file read here: one more than the service takes, so
/// it is the service that says a file is too large.
private let mostBytesRead = 50_000_001

/// How a screen's composer takes a pasted image or file.
@MainActor func filePaste(into added: Attachments) -> ComposerFilePaste {
    ComposerFilePaste(holdsFile: holdsFile) { board in
        let copied = copiedFiles(on: board)
        let picture = copied.isEmpty ? pictureData(on: board) : nil
        Task {
            var read = await readFiles(copied)
            if let picture { read.append(pickedFile(named: nil, picture)) }
            await added.add(read)
        }
    }
}

/// Whether what was copied is a file or a picture. Copied cells or styled
/// words often bring a picture of themselves beside their text, and the text
/// is meant.
@MainActor func holdsFile(_ board: NSPasteboard) -> Bool {
    if !copiedFiles(on: board).isEmpty { return true }
    return board.string(forType: .string) == nil && pictureData(on: board) != nil
}

/// The files copied in Finder.
@MainActor private func copiedFiles(on board: NSPasteboard) -> [URL] {
    let found = board.readObjects(
        forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true])
    return (found as? [URL]) ?? []
}

/// The picture copied, such as a screenshot.
@MainActor private func pictureData(on board: NSPasteboard) -> Data? {
    let kinds = sentAsTheyAre + [.heic, .tiff]
    return kinds.lazy.compactMap { board.data(forType: .init($0.identifier)) }.first
}

/// Reads the files, away from the screen's own work. A folder, or a file that
/// cannot be read, comes with no bytes.
@concurrent func readFiles(_ files: [URL]) async -> [PickedFile] {
    files.map { file in
        // A handle opens files only, never an address on the network.
        let data = try? FileHandle(forReadingFrom: file).read(upToCount: mostBytesRead)
        return pickedFile(named: file.lastPathComponent, data)
    }
}

/// Reads what was dropped on a chat, in its order. A picture dragged from
/// another app comes as its bytes, and a file from Finder as its place.
@MainActor func readFiles(_ dropped: [NSItemProvider]) async -> [PickedFile] {
    var files: [PickedFile] = []
    for item in dropped {
        if let kind = item.registeredContentTypes(conformingTo: .image).first {
            files.append(pickedFile(named: item.suggestedName, await data(of: item, as: kind)))
        } else if let place = await data(of: item, as: .fileURL),
            let file = URL(dataRepresentation: place, relativeTo: nil), file.isFileURL
        {
            files += await readFiles([file])
        } else {
            files.append(pickedFile(named: item.suggestedName, nil))
        }
    }
    return files
}

@MainActor private func data(of item: NSItemProvider, as kind: UTType) async -> Data? {
    await withCheckedContinuation { read in
        _ = item.loadDataRepresentation(for: kind) { data, _ in read.resume(returning: data) }
    }
}

/// The file with what its bytes are. A PDF is no picture here, though the Mac
/// can draw one: the service reads its text.
nonisolated func pickedFile(named name: String?, _ data: Data?) -> PickedFile {
    guard let data, holdsPicture(data) else {
        return PickedFile(name: name, kind: .file, data: data)
    }
    return PickedFile(name: name, kind: .image, data: servable(data))
}

private nonisolated func holdsPicture(_ data: Data) -> Bool {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
        let kind = CGImageSourceGetType(source) as String?
    else { return false }
    return UTType(kind)?.conforms(to: .image) == true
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
