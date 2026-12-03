package com.award.log.mcp.tools;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Predicate;

/** Selects the effective covering mount in the diagnostic backend's Linux mount namespace. */
final class ServiceMountEvidence {
    private static final Path MOUNT_INFO = Path.of("/proc/self/mountinfo");
    private static final int MAX_MOUNTS = 4096;

    private ServiceMountEvidence() {}

    static Optional<Map<String, Object>> observe(Path target, Predicate<String> allowed) {
        try (var lines = Files.lines(MOUNT_INFO)) {
            return select(target, allowed, lines.limit(MAX_MOUNTS + 1).toList());
        } catch (IOException | SecurityException | UncheckedIOException ignored) {
            return Optional.empty();
        }
    }

    static Optional<Map<String, Object>> select(Path target, Predicate<String> allowed, List<String> lines) {
        if (lines.size() > MAX_MOUNTS || !allowed.test(target.toString())) {
            return Optional.empty();
        }
        Path deepest = null;
        boolean readOnly = false;
        boolean ambiguous = false;
        for (String line : lines) {
            String[] fields = line.split(" ");
            int separator = Arrays.asList(fields).indexOf("-");
            if (separator < 6 || separator + 3 >= fields.length || !fields[4].startsWith("/")) {
                return Optional.empty();
            }
            // The allowed failed path uses a restricted alphabet. Escaped mount
            // names cannot be its parent, so the raw segment comparison suffices.
            Path mount = Path.of(fields[4]);
            if (!target.startsWith(mount) || (deepest != null && mount.getNameCount() < deepest.getNameCount())) {
                continue;
            }
            if (mount.equals(deepest)) {
                ambiguous = true;
                continue;
            }
            deepest = mount;
            readOnly = option(fields[5], "ro") || option(fields[separator + 3], "ro");
            ambiguous = false;
        }
        if (deepest == null || ambiguous || !readOnly || !allowed.test(deepest.toString())) {
            return Optional.empty();
        }
        return Optional.of(Map.of("mount_point", deepest.toString(), "read_only", true,
                "source", "backend_mountinfo"));
    }

    private static boolean option(String raw, String option) {
        return Arrays.asList(raw.split(",")).contains(option);
    }
}
