// Reading a file the owner added: a picture of a kind the service takes goes
// as it is, another is turned into one it takes, any other file goes as a
// file, and copied words that bring a picture of themselves are words.

import AppKit
import Foundation
import ImageIO
import Testing
import UniformTypeIdentifiers

@testable import Screens

/// A made-up picture of one colour, as a file of this kind.
private func picture(_ kind: UTType, turned: Int = 1) throws -> Data {
    let space = CGColorSpace(name: CGColorSpace.sRGB)!
    let canvas = CGContext(
        data: nil, width: 40, height: 30, bitsPerComponent: 8, bytesPerRow: 0, space: space,
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    canvas.setFillColor(CGColor(red: 0.2, green: 0.4, blue: 0.6, alpha: 1))
    canvas.fill(CGRect(x: 0, y: 0, width: 40, height: 20))
    let made = NSMutableData()
    let writer = try #require(
        CGImageDestinationCreateWithData(made, kind.identifier as CFString, 1, nil))
    CGImageDestinationAddImage(
        writer, canvas.makeImage()!, [kCGImagePropertyOrientation: turned] as CFDictionary)
    #expect(CGImageDestinationFinalize(writer))
    return made as Data
}

private func kind(of data: Data) -> String? {
    CGImageSourceCreateWithData(data as CFData, nil).flatMap(CGImageSourceGetType) as String?
}

@Test(arguments: [UTType.png, .jpeg]) func aKindTheServiceTakesGoesAsItIs(_ kind: UTType) throws {
    let data = try picture(kind)
    #expect(servable(data) == data)
}

@Test func aPhonesPhotoBecomesAJpegThatKeepsItsTurn() throws {
    let made = servable(try picture(.heic, turned: 6))
    #expect(kind(of: made) == UTType.jpeg.identifier)
    let source = try #require(CGImageSourceCreateWithData(made as CFData, nil))
    let facts = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any]
    #expect(facts?[kCGImagePropertyOrientation] as? Int == 6)
}

@Test func aTiffKeepsItsSeeThroughParts() throws {
    let made = servable(try picture(.tiff))
    #expect(kind(of: made) == UTType.png.identifier)
    let source = try #require(CGImageSourceCreateWithData(made as CFData, nil))
    let facts = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any]
    #expect(facts?[kCGImagePropertyHasAlpha] as? Bool == true)
}

@Test func bytesThatAreNoPictureStayAsTheyAre() {
    let words = Data("made-up words".utf8)
    #expect(servable(words) == words)
}

@Test func aFileThatCantBeReadComesWithItsNameAndNoBytes() async {
    let gone = URL(fileURLWithPath: "/made-up/lamp.png")
    let folder = FileManager.default.temporaryDirectory
    let read = await readFiles([gone, folder])
    #expect(read.map(\.name) == ["lamp.png", folder.lastPathComponent])
    #expect(read.map(\.data) == [nil, nil])
}

/// A made-up PDF of one empty page.
private func paper() throws -> Data {
    let made = NSMutableData()
    var page = CGRect(x: 0, y: 0, width: 200, height: 200)
    let canvas = try #require(
        CGDataConsumer(data: made).flatMap { CGContext(consumer: $0, mediaBox: &page, nil) })
    canvas.beginPDFPage(nil)
    canvas.endPDFPage()
    canvas.closePDF()
    return made as Data
}

@Test func whatAFileIsGoesByItsBytes() throws {
    let photo = try picture(.png), pdf = try paper(), words = Data("made-up words".utf8)
    #expect(
        pickedFile(named: "lamp.txt", photo) == .init(name: "lamp.txt", kind: .image, data: photo))
    // The Mac can draw a PDF as a picture, and the service reads its text.
    #expect(pickedFile(named: "lamp.png", pdf) == .init(name: "lamp.png", kind: .file, data: pdf))
    #expect(pickedFile(named: "lamp.jpg", words).kind == .file)
}

@Test @MainActor func aFileDroppedFromFinderIsReadFromItsPlace() async throws {
    let folder = FileManager.default.temporaryDirectory
        .appending(path: "drop-\(UUID().uuidString)", directoryHint: .isDirectory)
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
    defer { try? FileManager.default.removeItem(at: folder) }
    let notes = folder.appending(path: "notes.tex")
    try Data("made-up notes".utf8).write(to: notes)
    let dropped = NSItemProvider(object: notes as NSURL)
    // An address of a web page is no file, and is never fetched.
    let page = NSItemProvider(object: NSURL(string: "https://example.com/lamp.pdf")!)
    let read = await readFiles([dropped, page])
    #expect(read.map(\.name) == ["notes.tex", nil])
    #expect(read.map(\.data) == [Data("made-up notes".utf8), nil])
}

@Test @MainActor func aFileCopiedInFinderIsAFile() {
    let board = NSPasteboard.withUniqueName()
    board.clearContents()
    board.writeObjects([URL(fileURLWithPath: "/made-up/notes.pdf") as NSURL])
    #expect(holdsFile(board))
    board.clearContents()
    board.writeObjects([URL(string: "https://example.com/notes.pdf")! as NSURL])
    #expect(!holdsFile(board))
}

@Test @MainActor func copiedWordsWithAPictureOfThemselvesAreWords() throws {
    let board = NSPasteboard.withUniqueName()
    board.clearContents()
    board.setData(try picture(.png), forType: .png)
    #expect(holdsFile(board))
    board.setString("made-up cells", forType: .string)
    #expect(!holdsFile(board))
}
