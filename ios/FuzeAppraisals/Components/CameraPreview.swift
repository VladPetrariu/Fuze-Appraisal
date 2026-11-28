import AVFoundation
import ImageIO
import SwiftUI
import UIKit

/// The live picture from the back camera, filling its frame.
struct CameraPreview: UIViewRepresentable {
    let session: AVCaptureSession

    func makeUIView(context: Context) -> PreviewView {
        let view = PreviewView()
        view.previewLayer.session = session
        view.previewLayer.videoGravity = .resizeAspectFill
        // The app is portrait only, so the picture always stays upright at 90°.
        if let connection = view.previewLayer.connection, connection.isVideoRotationAngleSupported(90) {
            connection.videoRotationAngle = 90
        }
        return view
    }

    func updateUIView(_ view: PreviewView, context: Context) {}

    final class PreviewView: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var previewLayer: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
    }
}

enum CameraError: Error {
    case notReady
    case unreadablePhoto
}

/// The back wide-angle camera for the walk-around. The session is configured, started and stopped
/// on its own queue, never on the main thread.
@MainActor
@Observable
final class CameraController {
    enum Availability: Equatable {
        /// Asking for access or starting the session.
        case starting
        /// The preview is running and `capturePhoto()` works.
        case live
        /// The Simulator has no camera.
        case simulator
        /// No back camera, or it couldn't be started.
        case unavailable
        /// Camera access is off in Settings.
        case denied
    }

    private(set) var availability: Availability

    /// Made on the first `start()`, so creating a controller costs nothing.
    @ObservationIgnored private var engine: CaptureEngine?
    @ObservationIgnored private var rotation: AVCaptureDevice.RotationCoordinator?

    init() {
        #if targetEnvironment(simulator)
        availability = .simulator
        #else
        availability = .starting
        #endif
    }

    /// The running session, for `CameraPreview`. Nil until `availability` is `.live`.
    var session: AVCaptureSession? { availability == .live ? engine?.session : nil }

    /// Asks for camera access the first time, then starts the session. Call it when the step
    /// appears, from `.task`, so leaving the step before access is granted starts nothing.
    func start() async {
        #if !targetEnvironment(simulator)
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            break
        case .notDetermined:
            guard await AVCaptureDevice.requestAccess(for: .video) else {
                availability = .denied
                return
            }
        default:
            availability = .denied
            return
        }
        guard !Task.isCancelled else { return }
        let engine = engine ?? CaptureEngine()
        self.engine = engine
        guard let device = await engine.start() else {
            availability = .unavailable
            return
        }
        rotation = AVCaptureDevice.RotationCoordinator(device: device, previewLayer: nil)
        availability = .live
        #endif
    }

    /// Stops the session. Call it when the step disappears.
    func stop() {
        engine?.stop()
    }

    /// Takes one photo and returns it upright, already scaled to `PhotoStore.maxLongEdge`, so the
    /// full-size photo is never kept in memory.
    func capturePhoto() async throws -> UIImage {
        guard availability == .live, let engine else { throw CameraError.notReady }
        // Upright even when the phone is turned sideways for a wide shot.
        let angle = rotation?.videoRotationAngleForHorizonLevelCapture ?? 90
        return try await engine.capture(rotationAngle: angle)
    }

    /// What the Simulator saves instead of a photo: a dark card with the shot's name, so the
    /// photo store and the upload can be tried without a camera.
    nonisolated static func placeholderPhoto(for shot: WalkAroundShot, index: Int) -> UIImage {
        let size = CGSize(width: PhotoStore.maxLongEdge, height: PhotoStore.maxLongEdge * 3 / 4)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        return UIGraphicsImageRenderer(size: size, format: format).image { context in
            UIColor(hex: 0x16161A).setFill()
            context.fill(CGRect(origin: .zero, size: size))
            let symbol = UIImage(systemName: "car.side", withConfiguration: UIImage.SymbolConfiguration(pointSize: 260, weight: .light))?
                .withTintColor(UIColor(hex: 0x3A3A42), renderingMode: .alwaysOriginal)
            if let symbol {
                symbol.draw(at: CGPoint(x: (size.width - symbol.size.width) / 2, y: size.height * 0.2))
            }
            let style = NSMutableParagraphStyle()
            style.alignment = .center
            let title: [NSAttributedString.Key: Any] = [
                .font: UIFont.systemFont(ofSize: 96, weight: .semibold),
                .foregroundColor: UIColor(hex: 0xF4F4F6),
                .paragraphStyle: style,
            ]
            let note: [NSAttributedString.Key: Any] = [
                .font: UIFont.systemFont(ofSize: 48),
                .foregroundColor: UIColor(hex: 0xA3A3AD),
                .paragraphStyle: style,
            ]
            NSString(string: shot.name).draw(in: CGRect(x: 0, y: size.height * 0.62, width: size.width, height: 120), withAttributes: title)
            NSString(string: "Photo \(index + 1) · Simulator placeholder")
                .draw(in: CGRect(x: 0, y: size.height * 0.62 + 130, width: size.width, height: 70), withAttributes: note)
        }
    }
}

/// The capture session and its photo output. Every call runs on one serial queue.
private final class CaptureEngine: @unchecked Sendable {
    let session = AVCaptureSession()
    private let output = AVCapturePhotoOutput()
    private let queue = DispatchQueue(label: "FuzeAppraisals.camera")
    /// Only touched on `queue`.
    private var device: AVCaptureDevice?
    /// The photo output holds its delegate weakly, so each capture in flight is kept here.
    private var captures: [Int64: PhotoCapture] = [:]

    /// Configures the session the first time, then starts it. Returns the camera, or nil when
    /// there's no back wide-angle camera.
    func start() async -> AVCaptureDevice? {
        await withCheckedContinuation { continuation in
            queue.async {
                continuation.resume(returning: self.configureAndRun())
            }
        }
    }

    func stop() {
        queue.async {
            if self.session.isRunning { self.session.stopRunning() }
        }
    }

    func capture(rotationAngle: CGFloat) async throws -> UIImage {
        try await withCheckedThrowingContinuation { continuation in
            queue.async {
                guard self.session.isRunning else {
                    continuation.resume(throwing: CameraError.notReady)
                    return
                }
                if let connection = self.output.connection(with: .video), connection.isVideoRotationAngleSupported(rotationAngle) {
                    connection.videoRotationAngle = rotationAngle
                }
                let settings = AVCapturePhotoSettings()
                let id = settings.uniqueID
                let capture = PhotoCapture(continuation: continuation) { [weak self] in
                    self?.queue.async { self?.captures[id] = nil }
                }
                self.captures[id] = capture
                self.output.capturePhoto(with: settings, delegate: capture)
            }
        }
    }

    private func configureAndRun() -> AVCaptureDevice? {
        if device == nil {
            guard let camera = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back),
                  let input = try? AVCaptureDeviceInput(device: camera) else { return nil }
            session.beginConfiguration()
            session.sessionPreset = .photo
            guard session.canAddInput(input), session.canAddOutput(output) else {
                session.commitConfiguration()
                return nil
            }
            session.addInput(input)
            session.addOutput(output)
            session.commitConfiguration()
            device = camera
        }
        if !session.isRunning { session.startRunning() }
        return device
    }
}

/// The delegate for one photo. Turns the captured file into an upright `UIImage` scaled to
/// `PhotoStore.maxLongEdge`, off the main thread.
private final class PhotoCapture: NSObject, AVCapturePhotoCaptureDelegate {
    private var continuation: CheckedContinuation<UIImage, Error>?
    private let onFinish: () -> Void

    init(continuation: CheckedContinuation<UIImage, Error>, onFinish: @escaping () -> Void) {
        self.continuation = continuation
        self.onFinish = onFinish
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        if let error {
            resume(with: .failure(error))
        } else if let data = photo.fileDataRepresentation(), let image = Self.downsampled(data) {
            resume(with: .success(image))
        } else {
            resume(with: .failure(CameraError.unreadablePhoto))
        }
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishCaptureFor resolvedSettings: AVCaptureResolvedPhotoSettings, error: Error?) {
        // Only answers when no photo arrived.
        resume(with: .failure(error ?? CameraError.unreadablePhoto))
        onFinish()
    }

    private func resume(with result: Result<UIImage, Error>) {
        continuation?.resume(with: result)
        continuation = nil
    }

    /// Decodes straight to the smaller size, with the photo's orientation applied.
    private static func downsampled(_ data: Data) -> UIImage? {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceThumbnailMaxPixelSize: PhotoStore.maxLongEdge,
        ]
        guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else { return nil }
        return UIImage(cgImage: image)
    }
}
