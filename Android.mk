LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_DEVICE),q968)
include $(call all-subdir-makefiles,$(LOCAL_PATH))
endif
