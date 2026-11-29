// Included in mainui.cpp from the pinned Flycast revision.
#include "emuatlas-save-bridge.hpp"
#include "serialize.h"
#include "hw/pvr/Renderer_if.h"

static emuatlas::SaveBridge saveBridge("Flycast-2.7-emuatlas-1");
static std::string flycastRenderedContent;

static bool flycastBridgeSave(const emuatlas::fs::path& file)
{
    try
    {
        Serializer sizing;
        dc_serialize(sizing);
        if (sizing.size() == 0 || sizing.size() > 128 * 1024 * 1024)
            return false;
        std::vector<u8> bytes(sizing.size());
        Serializer state(bytes.data(), bytes.size());
        dc_serialize(state);
        // The dry run reserves capacity. The serializer reports the actual payload length.
        if (state.size() == 0 || state.size() > bytes.size())
            return false;
        std::ofstream output(file, std::ios::binary);
        output.write(reinterpret_cast<const char*>(bytes.data()), state.size());
        output.close();
        if (!output)
            return false;
    }
    catch (const std::exception& e)
    {
        WARN_LOG(SAVESTATE, "EmuAtlas: cannot capture state: %s", e.what());
        return false;
    }

    try
    {
        int width = 0, height = 0;
        std::vector<u8> rgb;
        if (renderer && renderer->GetLastFrame(rgb, width, height)
            && width > 0 && height > 0 && std::int64_t(width) * height <= 4194304
            && rgb.size() == std::size_t(width) * height * 3)
        {
            std::vector<std::uint32_t> pixels(rgb.size() / 3);
            for (std::size_t i = 0; i < pixels.size(); ++i)
                pixels[i] = (std::uint32_t(rgb[i * 3]) << 16) | (std::uint32_t(rgb[i * 3 + 1]) << 8) | rgb[i * 3 + 2];
            saveBridge.preview(width, height, pixels.data());
        }
    }
    catch (const std::exception& e)
    {
        WARN_LOG(SAVESTATE, "EmuAtlas: cannot capture preview: %s", e.what());
    }
    return true;
}

static bool flycastBridgeLoad(const emuatlas::fs::path& file)
{
    const auto state = emuatlas::read_file(file, 128 * 1024 * 1024);
    if (state.empty())
        return false;
    Deserializer reader(state.data(), state.size());
    emu.loadstate(reader);
    if (reader.size() != state.size())
        return false;

    // Display a restored frame, then stop before accepting further player input.
    emu.start();
    try
    {
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(1);
        bool frame = false;
        do
        {
            frame = emu.render();
        }
        while (!frame && emu.running() && std::chrono::steady_clock::now() < deadline);
        if (frame && imguiDriver)
            imguiDriver->present();
        emu.stop();
        return frame && imguiDriver && !emu.running();
    }
    catch (...)
    {
        emu.stop();
        throw;
    }
}

static const emuatlas::SaveHooks flycastSaveHooks{
    [] { return dc_savestateAllowed() && !settings.raHardcoreMode && !gui_is_open() && !config::GGPOEnable
                && flycastRenderedContent == settings.content.path && (emu.running() || saveBridge.ownsPause()); },
    [] { return !emu.running(); },
    [] { emu.stop(); return !emu.running(); },
    [] { emu.start(); return emu.running(); },
    [] { return settings.content.path; },
    flycastBridgeSave,
    flycastBridgeLoad
};
