#include <algorithm>
#include <chrono>
#include <cstdint>
#include <string>
#include <thread>

#include "hilog/log.h"
#include "multimodalinput/oh_input_manager.h"
#include "multimodalinput/oh_key_code.h"
#include "napi/native_api.h"

namespace {
constexpr int32_t FINGER_ID = 0;
constexpr int32_t MIN_SWIPE_STEPS = 4;
constexpr int32_t MAX_SWIPE_STEPS = 24;

int64_t NowMillis()
{
    auto now = std::chrono::system_clock::now().time_since_epoch();
    return std::chrono::duration_cast<std::chrono::milliseconds>(now).count();
}

int32_t ReadInt(napi_env env, napi_value value, int32_t fallback)
{
    int32_t result = fallback;
    napi_get_value_int32(env, value, &result);
    return result;
}

std::string ReadString(napi_env env, napi_value value)
{
    size_t length = 0;
    napi_get_value_string_utf8(env, value, nullptr, 0, &length);
    std::string result(length + 1, '\0');
    if (length > 0) {
        napi_get_value_string_utf8(env, value, &result[0], length + 1, &length);
    }
    result.resize(length);
    return result;
}

int32_t ClampInt(int32_t value, int32_t minValue, int32_t maxValue)
{
    return std::max(minValue, std::min(value, maxValue));
}

napi_value Number(napi_env env, int32_t value)
{
    napi_value result;
    napi_create_int32(env, value, &result);
    return result;
}

int32_t InjectTouch(int32_t action, int32_t x, int32_t y)
{
    Input_TouchEvent* event = OH_Input_CreateTouchEvent();
    if (event == nullptr) {
        return -1001;
    }
    OH_Input_SetTouchEventAction(event, action);
    OH_Input_SetTouchEventFingerId(event, FINGER_ID);
    OH_Input_SetTouchEventDisplayX(event, x);
    OH_Input_SetTouchEventDisplayY(event, y);
    OH_Input_SetTouchEventActionTime(event, NowMillis());
    int32_t code = OH_Input_InjectTouchEvent(event);
    OH_Input_DestroyTouchEvent(&event);
    return code;
}

int32_t InjectMouse(int32_t action, int32_t x, int32_t y, int32_t button)
{
    Input_MouseEvent* event = OH_Input_CreateMouseEvent();
    if (event == nullptr) {
        return -1003;
    }
    OH_Input_SetMouseEventAction(event, action);
    OH_Input_SetMouseEventDisplayX(event, x);
    OH_Input_SetMouseEventDisplayY(event, y);
    OH_Input_SetMouseEventButton(event, button);
    OH_Input_SetMouseEventActionTime(event, NowMillis());
    int32_t code = OH_Input_InjectMouseEvent(event);
    OH_Input_DestroyMouseEvent(&event);
    return code;
}

int32_t InjectMouseClick(int32_t x, int32_t y)
{
    int32_t move = InjectMouse(MOUSE_ACTION_MOVE, x, y, MOUSE_BUTTON_NONE);
    std::this_thread::sleep_for(std::chrono::milliseconds(20));
    int32_t down = InjectMouse(MOUSE_ACTION_BUTTON_DOWN, x, y, MOUSE_BUTTON_LEFT);
    std::this_thread::sleep_for(std::chrono::milliseconds(60));
    int32_t up = InjectMouse(MOUSE_ACTION_BUTTON_UP, x, y, MOUSE_BUTTON_LEFT);
    if (move != 0) {
        return move;
    }
    return down != 0 ? down : up;
}

int32_t InjectMouseLongClick(int32_t x, int32_t y, int32_t duration)
{
    duration = ClampInt(duration, 500, 2000);
    int32_t move = InjectMouse(MOUSE_ACTION_MOVE, x, y, MOUSE_BUTTON_NONE);
    if (move != 0) {
        return move;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(20));
    int32_t down = InjectMouse(MOUSE_ACTION_BUTTON_DOWN, x, y, MOUSE_BUTTON_LEFT);
    std::this_thread::sleep_for(std::chrono::milliseconds(duration));
    int32_t up = InjectMouse(MOUSE_ACTION_BUTTON_UP, x, y, MOUSE_BUTTON_LEFT);
    return down != 0 ? down : up;
}

int32_t InjectMouseDrag(int32_t startX, int32_t startY, int32_t endX, int32_t endY, int32_t duration, int32_t steps)
{
    int32_t code = InjectMouse(MOUSE_ACTION_MOVE, startX, startY, MOUSE_BUTTON_NONE);
    if (code != 0) {
        return code;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(20));
    code = InjectMouse(MOUSE_ACTION_BUTTON_DOWN, startX, startY, MOUSE_BUTTON_LEFT);
    for (int32_t i = 1; i < steps && code == 0; ++i) {
        int32_t x = startX + ((endX - startX) * i / steps);
        int32_t y = startY + ((endY - startY) * i / steps);
        std::this_thread::sleep_for(std::chrono::milliseconds(duration / steps));
        code = InjectMouse(MOUSE_ACTION_MOVE, x, y, MOUSE_BUTTON_LEFT);
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(duration / steps));
    int32_t up = InjectMouse(MOUSE_ACTION_BUTTON_UP, endX, endY, MOUSE_BUTTON_LEFT);
    return code != 0 ? code : up;
}

int32_t InjectKeyAction(int32_t action, int32_t keyCode)
{
    Input_KeyEvent* event = OH_Input_CreateKeyEvent();
    if (event == nullptr) {
        return -1002;
    }
    OH_Input_SetKeyEventAction(event, action);
    OH_Input_SetKeyEventKeyCode(event, keyCode);
    OH_Input_SetKeyEventActionTime(event, NowMillis());
    int32_t code = OH_Input_InjectKeyEvent(event);
    OH_Input_DestroyKeyEvent(&event);
    return code;
}

int32_t InjectKey(int32_t keyCode)
{
    int32_t down = InjectKeyAction(KEY_ACTION_DOWN, keyCode);
    std::this_thread::sleep_for(std::chrono::milliseconds(20));
    int32_t up = InjectKeyAction(KEY_ACTION_UP, keyCode);
    return down != 0 ? down : up;
}

int32_t KeyCodeForAscii(char ch)
{
    if (ch >= '0' && ch <= '9') {
        return KEYCODE_0 + (ch - '0');
    }
    if (ch >= 'a' && ch <= 'z') {
        return KEYCODE_A + (ch - 'a');
    }
    if (ch >= 'A' && ch <= 'Z') {
        return KEYCODE_A + (ch - 'A');
    }
    switch (ch) {
        case ' ':
            return KEYCODE_SPACE;
        case '.':
            return KEYCODE_PERIOD;
        case ',':
            return KEYCODE_COMMA;
        case '-':
            return KEYCODE_MINUS;
        case '/':
            return KEYCODE_SLASH;
        case '\n':
        case '\r':
            return KEYCODE_ENTER;
        default:
            return KEYCODE_UNKNOWN;
    }
}

napi_value Click(napi_env env, napi_callback_info info)
{
    size_t argc = 2;
    napi_value args[2] = {nullptr};
    napi_get_cb_info(env, info, &argc, args, nullptr, nullptr);
    if (argc < 2) {
        return Number(env, -2);
    }
    int32_t x = ReadInt(env, args[0], 0);
    int32_t y = ReadInt(env, args[1], 0);
    int32_t down = InjectTouch(TOUCH_ACTION_DOWN, x, y);
    std::this_thread::sleep_for(std::chrono::milliseconds(60));
    int32_t up = InjectTouch(TOUCH_ACTION_UP, x, y);
    int32_t touchCode = down != 0 ? down : up;
    if (touchCode == INPUT_PARAMETER_ERROR) {
        int32_t mouseCode = InjectMouseClick(x, y);
        OH_LOG_INFO(LOG_APP,
            "click %{public}d,%{public}d touchDown=%{public}d touchUp=%{public}d mouse=%{public}d",
            x, y, down, up, mouseCode);
        return Number(env, mouseCode);
    }
    OH_LOG_INFO(LOG_APP, "click %{public}d,%{public}d down=%{public}d up=%{public}d", x, y, down, up);
    return Number(env, touchCode);
}

napi_value LongClick(napi_env env, napi_callback_info info)
{
    size_t argc = 3;
    napi_value args[3] = {nullptr};
    napi_get_cb_info(env, info, &argc, args, nullptr, nullptr);
    if (argc < 2) {
        return Number(env, -2);
    }
    int32_t x = ReadInt(env, args[0], 0);
    int32_t y = ReadInt(env, args[1], 0);
    int32_t duration = argc >= 3 ? ReadInt(env, args[2], 700) : 700;
    int32_t down = InjectTouch(TOUCH_ACTION_DOWN, x, y);
    std::this_thread::sleep_for(std::chrono::milliseconds(ClampInt(duration, 500, 2000)));
    int32_t up = InjectTouch(TOUCH_ACTION_UP, x, y);
    int32_t touchCode = down != 0 ? down : up;
    if (touchCode == INPUT_PARAMETER_ERROR) {
        int32_t mouseCode = InjectMouseLongClick(x, y, duration);
        OH_LOG_INFO(LOG_APP,
            "longClick %{public}d,%{public}d duration=%{public}d touchDown=%{public}d touchUp=%{public}d mouse=%{public}d",
            x, y, duration, down, up, mouseCode);
        return Number(env, mouseCode);
    }
    OH_LOG_INFO(LOG_APP, "longClick %{public}d,%{public}d duration=%{public}d down=%{public}d up=%{public}d",
        x, y, duration, down, up);
    return Number(env, touchCode);
}

napi_value Swipe(napi_env env, napi_callback_info info)
{
    size_t argc = 5;
    napi_value args[5] = {nullptr};
    napi_get_cb_info(env, info, &argc, args, nullptr, nullptr);
    if (argc < 4) {
        return Number(env, -2);
    }
    int32_t startX = ReadInt(env, args[0], 0);
    int32_t startY = ReadInt(env, args[1], 0);
    int32_t endX = ReadInt(env, args[2], startX);
    int32_t endY = ReadInt(env, args[3], startY);
    int32_t duration = argc >= 5 ? ReadInt(env, args[4], 300) : 300;
    duration = ClampInt(duration, 80, 1500);
    int32_t steps = ClampInt(duration / 30, MIN_SWIPE_STEPS, MAX_SWIPE_STEPS);

    int32_t code = InjectTouch(TOUCH_ACTION_DOWN, startX, startY);
    for (int32_t i = 1; i < steps && code == 0; ++i) {
        int32_t x = startX + ((endX - startX) * i / steps);
        int32_t y = startY + ((endY - startY) * i / steps);
        std::this_thread::sleep_for(std::chrono::milliseconds(duration / steps));
        code = InjectTouch(TOUCH_ACTION_MOVE, x, y);
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(duration / steps));
    int32_t up = InjectTouch(TOUCH_ACTION_UP, endX, endY);
    if (code == INPUT_PARAMETER_ERROR || up == INPUT_PARAMETER_ERROR) {
        int32_t mouseCode = InjectMouseDrag(startX, startY, endX, endY, duration, steps);
        OH_LOG_INFO(LOG_APP,
            "swipe mouse fallback %{public}d,%{public}d -> %{public}d,%{public}d touch=%{public}d up=%{public}d mouse=%{public}d",
            startX, startY, endX, endY, code, up, mouseCode);
        return Number(env, mouseCode);
    }
    OH_LOG_INFO(LOG_APP, "swipe %{public}d,%{public}d -> %{public}d,%{public}d code=%{public}d up=%{public}d",
        startX, startY, endX, endY, code, up);
    return Number(env, code != 0 ? code : up);
}

napi_value KeyEvent(napi_env env, napi_callback_info info)
{
    size_t argc = 1;
    napi_value args[1] = {nullptr};
    napi_get_cb_info(env, info, &argc, args, nullptr, nullptr);
    if (argc < 1) {
        return Number(env, -2);
    }
    int32_t keyCode = ReadInt(env, args[0], KEYCODE_UNKNOWN);
    return Number(env, InjectKey(keyCode));
}

napi_value Text(napi_env env, napi_callback_info info)
{
    size_t argc = 1;
    napi_value args[1] = {nullptr};
    napi_get_cb_info(env, info, &argc, args, nullptr, nullptr);
    if (argc < 1) {
        return Number(env, -2);
    }
    std::string value = ReadString(env, args[0]);
    int32_t code = 0;
    for (char ch : value) {
        int32_t keyCode = KeyCodeForAscii(ch);
        if (keyCode == KEYCODE_UNKNOWN) {
            return Number(env, -3);
        }
        code = InjectKey(keyCode);
        if (code != 0) {
            return Number(env, code);
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(30));
    }
    return Number(env, code);
}

napi_value Init(napi_env env, napi_value exports)
{
    napi_property_descriptor descriptors[] = {
        {"click", nullptr, Click, nullptr, nullptr, nullptr, napi_default, nullptr},
        {"longClick", nullptr, LongClick, nullptr, nullptr, nullptr, napi_default, nullptr},
        {"swipe", nullptr, Swipe, nullptr, nullptr, nullptr, napi_default, nullptr},
        {"keyEvent", nullptr, KeyEvent, nullptr, nullptr, nullptr, napi_default, nullptr},
        {"text", nullptr, Text, nullptr, nullptr, nullptr, napi_default, nullptr},
    };
    napi_define_properties(env, exports, sizeof(descriptors) / sizeof(descriptors[0]), descriptors);
    return exports;
}

static napi_module nativeModule = {
    .nm_version = 1,
    .nm_flags = 0,
    .nm_filename = nullptr,
    .nm_register_func = Init,
    .nm_modname = "entry",
    .nm_priv = nullptr,
    .reserved = {0},
};
} // namespace

extern "C" __attribute__((constructor)) void RegisterEntryModule()
{
    napi_module_register(&nativeModule);
}
