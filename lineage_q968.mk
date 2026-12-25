#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#

# Inherit from those products. Most specific first.
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base_telephony.mk)

# Inherit some common Lineage stuff.
$(call inherit-product, vendor/lineage/config/common_full_phone.mk)

# Inherit from q968 device.
$(call inherit-product, device/sunelan/q968/device.mk)

PRODUCT_DEVICE := q968
PRODUCT_NAME := lineage_q968
PRODUCT_BRAND := Sunelan
PRODUCT_MODEL := Q968
PRODUCT_MANUFACTURER := FIH

PRODUCT_GMS_CLIENTID_BASE := android-sunelan

PRODUCT_BUILD_PROP_OVERRIDES += \
    BuildDesc="YQ5_10CN_FIH-user 13 TP1A.220624.014 10CN_0_480 release-keys" \
    BuildFingerprint=Sunelan/YQ5_10CN_FIH/YQ5:13/TP1A.220624.014/10CN_0_480:user/release-keys
