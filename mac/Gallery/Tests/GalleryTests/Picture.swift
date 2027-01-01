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
/// at the width given. It takes the look given, never the Mac's.
@MainActor func picture(
    of view: some View, width: CGFloat, look: NSAppearance.Name = .aqua
) -> NSImage {
    let host = NSHostingView(
        rootView: view.frame(width: width).fixedSize(horizontal: false, vertical: true))
    host.appearance = NSAppearance(named: look)
    let size = host.fittingSize
    host.frame = CGRect(origin: .zero, size: size)
    host.layoutSubtreeIfNeeded()
    return picture(from: host)
}

/// What the view shows now, one pixel to a point.
@MainActor private func picture(from host: NSView) -> NSImage {
    let size = host.bounds.size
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
    of view: some View, width: CGFloat = 720, look: NSAppearance.Name = .aqua,
    named name: String, in folder: String,
    sourceLocation: SourceLocation = #_sourceLocation
) {
    _ = Typefaces.load()
    expect(
        picture(of: view, width: width, look: look), named: name, in: folder,
        sourceLocation: sourceLocation)
}

/// The same for a view that is in a window already.
@MainActor func expectPicture(
    from host: NSView, named name: String, in folder: String,
    sourceLocation: SourceLocation = #_sourceLocation
) {
    expect(picture(from: host), named: name, in: folder, sourceLocation: sourceLocation)
}

@MainActor private func expect(
    _ picture: NSImage, named name: String, in folder: String, sourceLocation: SourceLocation
) {
    let failure = verifySnapshot(
        of: picture,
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
