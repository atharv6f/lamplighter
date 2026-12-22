// The sites a search of the web found, read from the text the search tool
// gave, so an opened step lists them in place of a page of text.

import LinkRecords
import Ports

/// One page a search found.
public struct FoundSite: Sendable, Equatable {
    /// Its title, in the page's own words.
    public let title: RecordText
    /// Its address, checked as a reply's link is.
    public let address: WebAddress

    /// Makes the site from its title and its address.
    public init(title: RecordText, address: WebAddress) {
        self.title = title
        self.address = address
    }
}

/// The sites in a search's result, best first. Empty for any other text, and
/// when one address is not safe to offer as a link: the text is then shown
/// as it is, so no site goes missing from the list unseen.
///
/// The tool writes "1. Title" at the start of a line and the address under
/// it. It sets every line a page wrote in by three spaces, so a page cannot
/// add a site of its own here.
func foundSites(_ result: MarkedText) -> [FoundSite] {
    let lines = cleaned(result).text.text.split(separator: "\n", omittingEmptySubsequences: false)
    var sites: [FoundSite] = []
    for (first, second) in zip(lines, lines.dropFirst()) {
        guard let title = first.wholeMatch(of: /[0-9]+\. (.+)/)?.1,
            let address = second.wholeMatch(of: /\ {3}URL: (.+)/)?.1
        else { continue }
        guard let checked = checkedWebAddress(String(address)) else { return [] }
        sites.append(FoundSite(title: RecordText(String(title)), address: checked))
    }
    return sites
}
