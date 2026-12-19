package com.award.log.mcp.tools;

import java.io.IOException;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.SecureDirectoryStream;
import java.nio.file.attribute.PosixFileAttributeView;
import java.nio.file.attribute.PosixFileAttributes;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Predicate;
import java.util.regex.Pattern;

/** Read metadata only for bounded, policy-approved paths present in a failed unit's output. */
final class ServicePathEvidence {

    private static final Pattern FAILED = Pattern.compile("(?m)^\\h*Active:\\h+failed\\b");
    private static final Pattern PATH_ERROR = Pattern.compile(
            "(?im)(?:^|\\h)(/[A-Za-z0-9_./@+,-]{1,240}):\\h+(Not a directory|No such file or directory|Permission denied)\\h*$");
    private static final int MAX_PATHS = 3;
    private static final int MAX_COMPONENTS = 24;

    private ServicePathEvidence() {
    }

    static boolean failedHeader(String output) {
        return output != null && FAILED.matcher(output.split("\\R\\h*\\R", 2)[0]).find();
    }

    static List<Map<String, Object>> fromStatus(String output, Predicate<String> allowed) {
        return fromStatus(output, allowed, false);
    }

    static List<Map<String, Object>> fromStatus(String output, Predicate<String> allowed,
                                                boolean verifiedCaptureUser) {
        if (!failedHeader(output)) {
            return List.of();
        }
        var matches = PATH_ERROR.matcher(output);
        Map<String, Map<String, Object>> observations = new LinkedHashMap<>();
        while (observations.size() < MAX_PATHS && matches.find()) {
            String source = matches.group(1);
            if (observations.containsKey(source) || !allowed.test(source)) {
                continue;
            }
            Path path = Path.of(source);
            if (!path.normalize().toString().equals(source) || path.getNameCount() > MAX_COMPONENTS) {
                continue;
            }
            int errno = switch (matches.group(2).toLowerCase(java.util.Locale.ROOT)) {
                case "not a directory" -> 20;
                case "no such file or directory" -> 2;
                default -> 13;
            };
            observations.put(source, Map.of("operation_path", source, "errno", errno,
                    "components", inspect(path, allowed, errno == 13 && verifiedCaptureUser)));
        }
        return List.copyOf(observations.values());
    }

    private static List<Map<String, Object>> inspect(Path path, Predicate<String> allowed, boolean completeChain) {
        try (DirectoryStream<Path> root = Files.newDirectoryStream(path.getRoot())) {
            if (root instanceof SecureDirectoryStream<Path> directory) {
                List<Map<String, Object>> rows = new ArrayList<>();
                if (completeChain) {
                    var view = directory.getFileAttributeView(PosixFileAttributeView.class);
                    if (view == null) {
                        return List.of();
                    }
                    rows.add(component(path.getRoot(), view.readAttributes()));
                }
                inspect(directory, path, path.getRoot(), 0, allowed, completeChain, rows);
                return rows;
            }
        } catch (IOException | UnsupportedOperationException | SecurityException ignored) {
            // An unreadable or unsupported path contributes no evidence.
        }
        return List.of();
    }

    private static void inspect(SecureDirectoryStream<Path> directory, Path target, Path current, int index,
                                Predicate<String> allowed, boolean completeChain,
                                List<Map<String, Object>> rows) throws IOException {
        Path name = target.getName(index);
        Path path = current.resolve(name);
        boolean inScope = completeChain || allowed.test(path.toString());
        PosixFileAttributes attrs;
        try {
            var view = directory.getFileAttributeView(name, PosixFileAttributeView.class, LinkOption.NOFOLLOW_LINKS);
            if (view == null) {
                rows.clear();
                return;
            }
            attrs = view.readAttributes();
        } catch (NoSuchFileException missing) {
            if (inScope) {
                rows.add(Map.of("path", path.toString(), "missing", true));
            }
            return;
        }
        if (attrs.isSymbolicLink()) {
            rows.clear();
            return;
        }
        if (inScope) {
            rows.add(component(path, attrs));
        }
        if (attrs.isDirectory() && index + 1 < target.getNameCount()) {
            try (var child = directory.newDirectoryStream(name, LinkOption.NOFOLLOW_LINKS)) {
                inspect(child, target, path, index + 1, allowed, completeChain, rows);
            }
        }
    }

    private static Map<String, Object> component(Path path, PosixFileAttributes attrs) {
        return Map.of("path", path.toString(),
                "mode", (attrs.isDirectory() ? "d" : "-") + PosixFilePermissions.toString(attrs.permissions()),
                "owner", attrs.owner().getName(), "group", attrs.group().getName());
    }
}
