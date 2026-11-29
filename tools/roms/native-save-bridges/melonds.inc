// Included from EmuThread::run(), on the thread that owns the DS.
emuatlas::SaveBridge saveBridge("melonDS-1.1-emuatlas-1");
const emuatlas::SaveHooks melonSaveHooks{
    [&] { return emuActive && emuInstance->cartInserted() && emuInstance->instanceID == 0
                && !emuInstance->gbaCartInserted(); },
    [&] { return emuStatus == emuStatus_Paused; },
    [&] {
        emuPause(false);
        handleMessages();
        return emuStatus == emuStatus_Paused;
    },
    [&] {
        emuUnpause(false);
        handleMessages();
        return emuStatus == emuStatus_Running;
    },
    [&] {
        return (emuatlas::fs::path(emuInstance->baseROMDir) / emuInstance->baseROMName).string();
    },
    [&](const emuatlas::fs::path& file) {
        if (!emuInstance->saveState(file.string(), false))
            return false;
        auto& gpu = emuInstance->nds->GPU;
        const auto* top = gpu.Framebuffer[gpu.FrontBuffer][0].get();
        const auto* bottom = gpu.Framebuffer[gpu.FrontBuffer][1].get();
        if (top && bottom && videoRenderer == 0)
        {
            std::vector<std::uint32_t> pixels;
            pixels.reserve(256 * 384);
            pixels.insert(pixels.end(), top, top + 256 * 192);
            pixels.insert(pixels.end(), bottom, bottom + 256 * 192);
            saveBridge.preview(256, 384, pixels.data());
        }
        return true;
    },
    [&](const emuatlas::fs::path& file) {
        if (!emuInstance->loadState(file.string(), false))
            return false;
        if (emuInstance->nds->GPU.GetRenderer3D().NeedsShaderCompile())
            compileShaders();
        const auto lines = emuInstance->nds->RunFrame();
        if (!useOpenGL)
        {
            frontBufferLock.lock();
            frontBuffer = emuInstance->nds->GPU.FrontBuffer;
            frontBufferLock.unlock();
        }
        else
        {
            frontBuffer = emuInstance->nds->GPU.FrontBuffer;
            emuInstance->drawScreenGL();
        }
        emit windowUpdate();
        return lines > 1 && emuStatus == emuStatus_Paused;
    }
};
