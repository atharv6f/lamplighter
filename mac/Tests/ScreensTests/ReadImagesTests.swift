// Reading an image the owner added: a kind the service takes goes as it is,
// another is turned into one it takes, and copied words that bring a picture
// of themselves are words.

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

@Test func aFileThatCantBeReadComesEmptyWithItsName() async {
    let gone = URL(fileURLWithPath: "/made-up/lamp.png")
    let read = await readImages([gone])
    #expect(read.map(\.name) == ["lamp.png"])
    #expect(read.map(\.data) == [Data()])
}

@Test @MainActor func copiedWordsWithAPictureOfThemselvesAreWords() throws {
    let board = NSPasteboard.withUniqueName()
    board.clearContents()
    board.setData(try picture(.png), forType: .png)
    #expect(holdsImage(board))
    board.setString("made-up cells", forType: .string)
    #expect(!holdsImage(board))
}
