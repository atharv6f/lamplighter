// One source of the app: a link, its own store, and the reads its screens
// make. The main service, the reader and the trial copy are each one, and
// nothing read from one is put in another's store.

import LinkRecords
import Ports

/// A link with its own store and its own reads.
///
/// The client alone writes the store. What it applies reaches the loader, so
/// the reads that a line feeds, and the reads that wait for the service to
/// serve, are sent again.
@MainActor public final class Source {
    /// The role the service must give in its hello.
    public let role: LinkRole
    /// This source's store, which no other source writes.
    public let store: Store
    /// This source's link client.
    public let client: LinkClient
    /// This source's reads.
    public let loader: ReadLoader
    /// The forms of jobs left while the source's service drafts their check.
    public let jobFormsLeft = JobsFormsLeft()
    /// The files of this source's images.
    public let imageFiles: ImageFiles
    /// The app's clock the source's link and reads wait on. A question's
    /// card drawn from the source waits on it too.
    public let clock: any Clock
    /// Told when the service deleted a session, so a shell showing it can
    /// go home: the store only drops what it held of it.
    public var sessionDeleted: @MainActor (SessionId) -> Void = { _ in }
    private var linkedBefore = false

    /// Makes a source of the role, with a store of its own.
    public init(
        role: LinkRole, transport: any LineTransport, clock: any Clock, log: any EventLog,
        appVersion: String
    ) {
        self.role = role
        self.clock = clock
        let store = Store()
        let client = LinkClient(
            store: store, transport: transport, clock: clock, log: log, role: role,
            appVersion: appVersion)
        let loader = ReadLoader(client: client, store: store, clock: clock)
        self.store = store
        self.client = client
        self.loader = loader
        imageFiles = ImageFiles(client: client)
        client.arrived = { arrivals in
            Task { await loader.take(arrivals) }
        }
        // Every screen is read again only while the link opens its stream,
        // and `linked()` sends every held read again then, so only a deleted
        // session is left for the source to pass on.
        client.screensMustKnow = { [weak self] followUp in
            if case .sessionDeleted(let session) = followUp {
                self?.sessionDeleted(session)
            }
        }
    }

    /// The source has linked. The first time, the base reads are opened and
    /// held, and what a screen asked for in vain before is sent. After that,
    /// every read an open screen holds is sent again, the base reads among
    /// them. Only the main source reads the enrolled keys, since the key signs
    /// for no other.
    public func linked() async {
        guard linkedBefore else {
            linkedBefore = true
            async let early: Void = loader.sendTheFailed()
            await loader.openBaseReads(signsWithTheKey: role == .service)
            await early
            return
        }
        await loader.reconnected()
    }
}

extension ReadLoader {
    /// Takes what a line from the service brought: the reads it feeds go
    /// again, and a new status may let the reads that waited for the service
    /// to serve go again.
    fileprivate func take(_ arrivals: [ReadArrival]) async {
        await arrived(arrivals)
        if arrivals.contains(where: { if case .statusSignal = $0 { true } else { false } }) {
            await statusChanged()
        }
    }
}
