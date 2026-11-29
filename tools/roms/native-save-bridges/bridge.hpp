// Private, file-based save history protocol for an emulator owned by the launcher.
#pragma once

#include <chrono>
#include <cstdlib>
#include <ctime>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <functional>
#include <sstream>
#include <string>
#include <utility>

namespace emuatlas
{
namespace fs = std::filesystem;

inline std::string read_file(const fs::path& path, std::size_t maximum)
{
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    const auto size = file.tellg();
    if (size < 0 || static_cast<std::size_t>(size) > maximum)
        return {};
    std::string bytes(static_cast<std::size_t>(size), '\0');
    file.seekg(0);
    return file.read(bytes.data(), size) ? bytes : std::string{};
}

struct SaveHooks
{
    std::function<bool()> eligible, paused, pause, resume;
    std::function<std::string()> media;
    std::function<bool(const fs::path&)> save, load;
};

class SaveBridge
{
public:
    explicit SaveBridge(std::string version) : version_(std::move(version))
    {
        const char* env = std::getenv("EMUATLAS_SAVE_BRIDGE_DIR");
        if (env && fs::path(env).is_absolute())
        {
            root_ = env;
            media_ = read_file(root_ / "media", 8192);
        }
    }

    void poll(const SaveHooks& emu)
    {
        using Clock = std::chrono::steady_clock;
        const auto now = Clock::now();
        if (root_.empty() || media_.empty() || now < next_poll_)
            return;
        next_poll_ = now + std::chrono::milliseconds(15);

        if (!emu.eligible() || fs::path(emu.media()).lexically_normal() != fs::path(media_).lexically_normal())
        {
            if (ready_)
            {
                std::error_code error;
                fs::remove(root_ / "ready", error);
            }
            ready_ = owned_pause_ = false;
            return;
        }
        if (!ready_)
            ready_ = publish("ready", version_);

        std::time_t heartbeat = 0;
        std::istringstream(read_file(root_ / "heartbeat", 32)) >> heartbeat;
        if (std::abs(std::difftime(std::time(nullptr), heartbeat)) > 4)
        {
            if (owned_pause_)
                emu.resume();
            owned_pause_ = false;
            return;
        }

        unsigned long long sequence = 0;
        std::string action, trailing;
        std::istringstream command(read_file(root_ / "request", 64));
        if (!(command >> sequence >> action) || (command >> trailing) || sequence <= last_)
            return;
        last_ = sequence;

        bool ok = false;
        try
        {
            if (action == "pause")
            {
                if (!emu.paused())
                    owned_pause_ = emu.pause();
                ok = emu.paused();
            }
            else if (action == "release" || action == "resume")
            {
                ok = !(owned_pause_ || action == "resume") || emu.resume();
                if (ok)
                    owned_pause_ = false;
            }
            else if (emu.paused() && action == "save")
            {
                const auto temporary = root_ / "capture.part";
                if (emu.save(temporary))
                {
                    std::error_code error;
                    fs::rename(temporary, root_ / "capture", error);
                    ok = !error;
                }
            }
            else if (emu.paused() && (action == "load" || action == "recover"))
            {
                const auto path = root_ / (action == "load" ? "selected" : "backup");
                std::error_code error;
                const auto size = fs::file_size(path, error);
                if (!error && size > 0 && size <= 128 * 1024 * 1024)
                    ok = emu.load(path) && emu.paused();
            }
        }
        catch (const std::exception&)
        {
            ok = false;
        }
        publish("reply", std::to_string(sequence) + (ok ? " ok" : " failed"));
    }

    bool active() const { return ready_; }
    bool ownsPause() const { return owned_pause_; }

    void preview(int width, int height, const std::uint32_t* pixels) const
    {
        if (width <= 0 || height <= 0 || std::int64_t(width) * height > 4194304)
            return;
        // The host decodes a little-endian width/height followed by native RGB words.
        std::string bytes;
        bytes.reserve(8 + std::size_t(width) * height * 4);
        for (auto value : {width, height})
            for (int shift = 0; shift < 32; shift += 8)
                bytes.push_back(char((std::uint32_t(value) >> shift) & 255));
        bytes.append(reinterpret_cast<const char*>(pixels), std::size_t(width) * height * 4);
        publish("preview", bytes);
    }

private:
    bool publish(const char* name, const std::string& value) const
    {
        const auto temporary = root_ / (std::string(name) + ".part");
        std::ofstream output(temporary, std::ios::binary);
        output << value;
        output.close();
        if (!output)
            return false;
        std::error_code error;
        fs::rename(temporary, root_ / name, error);
        return !error;
    }

    fs::path root_;
    std::string version_, media_;
    std::chrono::steady_clock::time_point next_poll_{};
    unsigned long long last_ = 0;
    bool ready_ = false, owned_pause_ = false;
};
}
