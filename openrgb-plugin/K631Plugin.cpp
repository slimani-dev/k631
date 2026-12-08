#include "K631Plugin.h"
#include "RGBController_K631.h"

#include <QLabel>
#include <cstdio>

K631Plugin::~K631Plugin()
{
}

OpenRGBPluginInfo K631Plugin::GetPluginInfo()
{
    OpenRGBPluginInfo info;
    info.Name        = "K631 PRO";
    info.Description = "Redragon Castor K631 PRO: per-key Direct mode and the board's built-in effects";
    info.Version     = "1.0";
    info.Commit      = "";
    info.URL         = "https://github.com/slimani-dev/k631";
    info.Location    = OPENRGB_PLUGIN_LOCATION_SETTINGS;
    info.Label       = "K631 PRO";
    return info;
}

unsigned int K631Plugin::GetPluginAPIVersion()
{
    return OPENRGB_PLUGIN_API_VERSION;
}

void K631Plugin::Load(ResourceManagerInterface* resource_manager_ptr)
{
    rm = resource_manager_ptr;

    std::string path = K631Device::Find();
    if(path.empty())
    {
        std::fprintf(stderr, "[K631] keyboard not found (258a:0049 LED interface)\n");
        return;
    }
    K631Device* dev = new K631Device(path);
    if(!dev->IsOpen())
    {
        std::fprintf(stderr, "[K631] cannot open %s (udev rule installed?)\n", path.c_str());
        delete dev;
        return;
    }
    controller = new RGBController_K631(dev);
    rm->RegisterRGBController(controller);
}

QWidget* K631Plugin::GetWidget()
{
    QLabel* l = new QLabel(controller
        ? "K631 PRO is listed under Devices.\n\nDirect: live per-key colours (no flash writes).\nOther modes: the keyboard's own effects, stored on the board."
        : "K631 PRO not found. Plug it in and restart OpenRGB.");
    l->setWordWrap(true);
    l->setMargin(12);
    return l;
}

QMenu* K631Plugin::GetTrayMenu()
{
    return nullptr;
}

void K631Plugin::Unload()
{
    if(controller && rm)
    {
        rm->UnregisterRGBController(controller);
        delete controller;
        controller = nullptr;
    }
}
