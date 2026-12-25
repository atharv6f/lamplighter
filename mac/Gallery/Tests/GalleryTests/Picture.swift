// How the gallery takes a picture: the view in a host view with no window,
// drawn at a scale of 1 on a white page, and compared with the picture saved
// in the gallery's folder. A missing picture fails, and the picture library
// writes the new one in its place for the job to upload.

import AppKit
import Design
import SnapshotTesting
import SwiftUI
import Testing

/// The gallery's folder, found from this file's own place in it.
private let galleryFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // GalleryTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()

/// The view drawn into a picture one pixel to a point, as tall as it needs
/// at the width given.
@MainActor func picture(of view: some View, width: CGFloat) -> NSImage {
    let host = NSHostingView(
        rootView: view.frame(width: width).fixedSize(horizontal: false, vertical: true))
    // The canvas has no dark look, so the picture never takes the Mac's.
    host.appearance = NSAppearance(named: .aqua)
    let size = host.fittingSize
    host.frame = CGRect(origin: .zero, size: size)
    // A chat's talk measures its rows as they lay out, and takes their
    // heights on the next turns of the main loop.
    for _ in 0..<3 {
        host.layoutSubtreeIfNeeded()
        RunLoop.main.run(mode: .default, before: .distantPast)
    }
    let pixels = NSBitmapImageRep(
        bitmapDataPlanes: nil, pixelsWide: Int(size.width), pixelsHigh: Int(size.height),
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    pixels.size = size
    host.cacheDisplay(in: host.bounds, to: pixels)
    let image = NSImage(size: size)
    image.addRepresentation(pixels)
    return image
}

/// Compares the view's picture with the one saved as `name` in the gallery's
/// folder `folder`, and records an issue when they differ or none is saved.
@MainActor func expectPicture(
    of view: some View, width: CGFloat = 720, named name: String, in folder: String,
    sourceLocation: SourceLocation = #_sourceLocation
) {
    _ = Typefaces.load()
    let failure = verifySnapshot(
        of: picture(of: view, width: width),
        // A pixel may differ a little in colour where letters are smoothed;
        // a colour or a place that is wrong still fails.
        as: .image(precision: 1, perceptualPrecision: 0.98),
        snapshotDirectory: galleryFolder.appendingPathComponent(folder).path,
        testName: name)
    if let failure {
        Issue.record(Comment(rawValue: failure), sourceLocation: sourceLocation)
    }
}

/// A page of the gallery: the samples on the canvas's white, with room round
/// them, one under another.
@MainActor func whitePage<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
    VStack(alignment: .leading, spacing: 20, content: content)
        .padding(24)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Palette.bg)
}
