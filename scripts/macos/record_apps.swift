// record_apps: records chosen apps' windows and only their sound to a .mov (macOS 15+).
// `screencapture -v` can't record what a program plays (its -g records the microphone).
// ScreenCaptureKit, what Cmd-Shift-5 uses, can, and it can limit picture and sound to chosen
// apps, so other windows on top, notifications and other apps' sounds stay out of the video.
//   swiftc -O record_apps.swift -o record_apps
//   record_apps OUT.mov [--app NAME]... [--region x,y,w,h] [--seconds N]
// --app matches app names or bundle ids, ignoring case and spaces ("wine" matches Wine's
// processes); repeat it for the game and your panel. Without --app it records the whole main
// display and all sound. --region is in screen points from the top-left. It stops after N
// seconds (default 3600), on SIGINT or SIGTERM, or from the menu bar's recording indicator,
// and finishes the file each way. It writes OUT.start (the Unix time capture began) for
// subtitles.py. Exit codes: 0 finished, 1 failed, 2 no Screen Recording permission, 3 none of
// the --app apps is running, 64 bad usage. The permission belongs to the app this runs in
// (Terminal, iTerm, an IDE), not to this binary.
import AVFoundation
import CoreGraphics
import Foundation
import ScreenCaptureKit

func fail(_ message: String, _ code: Int32 = 1) -> Never {
    FileHandle.standardError.write(("record_apps: " + message + "\n").data(using: .utf8)!)
    exit(code)
}

var args = Array(CommandLine.arguments.dropFirst())
func option(_ name: String) -> String? {
    guard let i = args.firstIndex(of: name), i + 1 < args.count else { return nil }
    defer { args.removeSubrange(i...(i + 1)) }
    return args[i + 1]
}
var appNames: [String] = []
while let name = option("--app") { appNames.append(name.lowercased().replacingOccurrences(of: " ", with: "")) }
let seconds = Double(option("--seconds") ?? "3600") ?? 3600
let region: CGRect? = option("--region").flatMap { text in
    let n = text.split(separator: ",").compactMap { Double($0) }
    return n.count == 4 ? CGRect(x: n[0], y: n[1], width: n[2], height: n[3]) : nil
}
guard args.count == 1 else { fail("usage: record_apps OUT.mov [--app NAME]... [--region x,y,w,h] [--seconds N]", 64) }
let output = URL(fileURLWithPath: args[0])

func isChosen(_ app: SCRunningApplication) -> Bool {
    let name = app.applicationName.lowercased().replacingOccurrences(of: " ", with: "")
    let id = app.bundleIdentifier.lowercased()
    return appNames.contains { name.contains($0) || id.contains($0) }
}

final class Recorder: NSObject, SCStreamDelegate, SCRecordingOutputDelegate, SCStreamOutput {
    var stream: SCStream?
    var stopping = false

    func start() async {
        let content: SCShareableContent
        do {
            content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        } catch {
            fail("can't see the screen (\(error.localizedDescription)); grant Screen Recording permission to "
                 + "the app this runs in: System Settings > Privacy & Security > Screen Recording", 2)
        }
        let mainID = CGMainDisplayID()
        guard let display = content.displays.first(where: { $0.displayID == mainID }) ?? content.displays.first else {
            fail("no display")
        }
        let apps = content.applications.filter(isChosen)
        if !appNames.isEmpty && apps.isEmpty {
            let running = content.applications.map(\.applicationName).filter { !$0.isEmpty }.sorted()
            fail("none of the --app apps is running; running apps: " + running.joined(separator: ", "), 3)
        }
        let filter = appNames.isEmpty ? SCContentFilter(display: display, excludingWindows: [])
            : SCContentFilter(display: display, including: apps, exceptingWindows: [])

        let config = SCStreamConfiguration()
        let mode = CGDisplayCopyDisplayMode(display.displayID)
        let scale = mode.map { Double($0.pixelWidth) / Double($0.width) } ?? 2
        let rect = region.map { $0.offsetBy(dx: -display.frame.minX, dy: -display.frame.minY) }
            ?? CGRect(x: 0, y: 0, width: display.frame.width, height: display.frame.height)
        config.sourceRect = rect
        config.width = Int(rect.width * scale) & ~1
        config.height = Int(rect.height * scale) & ~1
        config.minimumFrameInterval = CMTime(value: 1, timescale: 30)
        config.showsCursor = true
        config.capturesAudio = true
        config.excludesCurrentProcessAudio = true
        config.sampleRate = 48000
        config.channelCount = 2

        let recording = SCRecordingOutputConfiguration()
        recording.outputURL = output
        recording.outputFileType = .mov
        recording.videoCodecType = .h264

        let stream = SCStream(filter: filter, configuration: config, delegate: self)
        self.stream = stream
        do {
            // The recording output writes the file; these outputs only drop the samples, so the
            // stream delivers both picture and sound whichever way the system wires it.
            let queue = DispatchQueue(label: "samples")
            try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
            try stream.addStreamOutput(self, type: .audio, sampleHandlerQueue: queue)
            try stream.addRecordingOutput(SCRecordingOutput(configuration: recording, delegate: self))
            try await stream.startCapture()
        } catch {
            fail("couldn't start recording: \(error.localizedDescription)")
        }
        try? "\(Date().timeIntervalSince1970)\n".write(to: URL(fileURLWithPath: output.path + ".start"),
                                                      atomically: true, encoding: .utf8)
        let what = appNames.isEmpty ? "the whole screen and all sound"
            : apps.map(\.applicationName).joined(separator: ", ") + " (picture and sound)"
        FileHandle.standardError.write("recording \(what) to \(output.path)\n".data(using: .utf8)!)
    }

    func stop() {
        guard !stopping, let stream else { return }
        stream.stopCapture { _ in }
        finishing()
    }

    // The recording output reports the finished file; don't hang if it never does.
    func finishing() {
        stopping = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 15) { fail("the video wasn't finished in time") }
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {}

    func stream(_ stream: SCStream, didStopWithError error: Error) {  // e.g. the menu bar's stop
        DispatchQueue.main.async { if !self.stopping { self.finishing() } }
    }

    func recordingOutputDidFinishRecording(_ recordingOutput: SCRecordingOutput) { exit(0) }

    func recordingOutput(_ recordingOutput: SCRecordingOutput, didFailWithError error: Error) {
        fail("recording failed: \(error.localizedDescription)")
    }
}

let recorder = Recorder()
var sources: [DispatchSourceSignal] = []
for sig in [SIGINT, SIGTERM] {
    signal(sig, SIG_IGN)
    let source = DispatchSource.makeSignalSource(signal: sig, queue: .main)
    source.setEventHandler { recorder.stop() }
    source.resume()
    sources.append(source)
}
Task { @MainActor in
    await recorder.start()
    DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { recorder.stop() }
}
dispatchMain()
