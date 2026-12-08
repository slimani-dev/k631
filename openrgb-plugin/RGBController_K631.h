#pragma once

#include "RGBController.h"
#include "K631Device.h"

#include <atomic>
#include <condition_variable>
#include <mutex>
#include <thread>

class RGBController_K631 : public RGBController
{
public:
    explicit RGBController_K631(K631Device* dev);
    ~RGBController_K631();

    void SetupZones() override;
    void ResizeZone(int zone, int new_size) override;

    void DeviceUpdateLEDs() override;
    void UpdateZoneLEDs(int zone) override;
    void UpdateSingleLED(int led) override;

    void DeviceUpdateMode() override;

private:
    void ReadBoardState();
    void WriterThread();
    bool WriteHardwareMode(int mode_index);

    K631Device*             dev;
    matrix_map_type         matrix;
    std::vector<unsigned int> matrix_cells;

    /* settings writes are debounced: sliders call UpdateMode on every step,
       and each write is a flash write */
    std::thread             writer;
    std::mutex              writer_lock;
    std::condition_variable writer_cv;
    bool                    write_pending = false;
    bool                    stopping      = false;
};
