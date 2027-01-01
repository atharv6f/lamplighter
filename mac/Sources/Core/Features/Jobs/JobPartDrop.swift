// Where a part that is dragged would land: on the side under the pointer, before
// the first part whose middle is under it. All places are measured on the same
// surface, as the page is drawn now.

import Foundation
import LinkRecords

#if canImport(CoreGraphics)
    import CoreGraphics
#endif

/// Where the parts and the sides of a job's page are drawn.
public struct JobPageFrames: Sendable {
    /// Each part on the page now.
    public var parts: [JobPart: CGRect] = [:]
    /// The two columns, whether or not a part stands in one.
    public var columns: [JobPageSide: CGRect] = [:]

    /// A page with nothing drawn yet.
    public init() {}
}

/// Where the part lands when it is let go at `pointer`. Nil before the columns
/// are drawn.
public func jobPartPlace(
    of part: JobPart, at pointer: CGPoint, in layout: JobLayout, frames: JobPageFrames
) -> JobPartPlace? {
    guard let side = side(at: pointer, frames) else { return nil }
    let others = layout[side].filter { $0 != part && frames.parts[$0] != nil }
    let under = others.first { pointer.y < (frames.parts[$0]?.midY ?? 0) }
    return JobPartPlace(side, before: under)
}

private func side(at pointer: CGPoint, _ frames: JobPageFrames) -> JobPageSide? {
    guard let left = frames.columns[.left], let right = frames.columns[.right] else { return nil }
    guard pointer.y >= min(left.minY, right.minY) else { return .top }
    // In a narrow window one column stands under the other.
    if right.minY >= left.maxY { return pointer.y < right.minY ? .left : .right }
    return pointer.x < (left.maxX + right.minX) / 2 ? .left : .right
}
