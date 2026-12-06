import { Lucide, type LucideIconName } from "@react-native-vector-icons/lucide";
import { Link, useIsFocused, usePreventRemove, type Href } from "expo-router";
import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  AccessibilityInfo,
  ActivityIndicator,
  Animated,
  Easing,
  Keyboard,
  KeyboardAvoidingView,
  Modal,
  PanResponder,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  useWindowDimensions,
  View,
  type DimensionValue,
  type StyleProp,
  type TextInputProps,
  type ViewStyle,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { resolveButtonState } from "./button-state";
import { feedingSummary, statusKind } from "./feed-status";
import type { HistoryRecord } from "@/lib/manual-feed";
import {
  Motion,
  MotionPressable,
  MotionScrollView,
  MotionSection,
  useMotionValue,
  useEntryProgress,
  useReducedMotion,
  useSkeletonPulse,
} from "./motion";

import {
  Colors,
  ControlSize,
  IconSize,
  InterFamilies,
  MaxContentWidth,
  Radii,
  Spacing,
  Typography,
} from "@/constants/theme";

type BentoCardProps = {
  children: ReactNode;
  tone?: "default" | "muted" | "inverse";
  gap?: number;
  flush?: boolean;
  style?: StyleProp<ViewStyle>;
  revealKey?: string;
  delay?: number;
};

export function BentoCard({
  children,
  tone = "default",
  gap = Spacing.cardGap,
  flush = false,
  style,
  revealKey,
  delay = 0,
}: BentoCardProps) {
  const Container = revealKey ? MotionSection : View;
  return (
    <Container
      key={revealKey}
      {...(revealKey ? { revealKey, delay } : {})}
      style={[
        styles.card,
        cardTones[tone],
        { gap },
        flush && styles.cardFlush,
        style,
      ]}
    >
      {children}
    </Container>
  );
}

export type ButtonVariant = "primary" | "secondary" | "text" | "inverse";

type ButtonSize = "default" | "compact";

type ButtonProps = {
  children: string;
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: LucideIconName;
  onPress?: () => void;
  disabled?: boolean;
  loading?: boolean;
  accessibilityHint?: string;
  style?: StyleProp<ViewStyle>;
};

export function Button({
  children,
  variant = "primary",
  size = "default",
  icon,
  onPress,
  disabled = false,
  loading = false,
  accessibilityHint,
  style,
}: ButtonProps) {
  const [focused, setFocused] = useState(false);
  const state = resolveButtonState({
    disabled,
    loading,
    hasAction: onPress !== undefined,
  });
  // A loading button keeps its normal colours; only a button that cannot act looks disabled.
  const visuallyDisabled = disabled || onPress === undefined;
  const labelColor =
    buttonLabelColors[variant][visuallyDisabled ? "disabled" : "enabled"];

  return (
    <MotionPressable
      accessibilityRole="button"
      accessibilityHint={accessibilityHint}
      accessibilityState={state.accessibilityState}
      disabled={state.disabled}
      onPress={onPress}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      hitSlop={size === "compact" ? compactHitSlop : undefined}
      android_ripple={{
        color:
          variant === "primary"
            ? Colors.light.rippleOnInk
            : Colors.light.rippleOnSurface,
      }}
      style={[
        styles.button,
        buttonVariants[variant],
        size === "compact" && styles.buttonCompact,
        visuallyDisabled && buttonDisabledVariants[variant],
        focused && styles.buttonFocused,
        focused &&
          variant === "inverse" && { outlineColor: Colors.light.onInk },
        style,
      ]}
    >
      {loading ? (
        <View
          aria-hidden
          accessibilityElementsHidden
          importantForAccessibility="no-hide-descendants"
        >
          <ActivityIndicator size="small" color={labelColor} />
        </View>
      ) : icon ? (
        <DecorativeIcon
          name={icon}
          color={labelColor}
          size={IconSize.default}
        />
      ) : null}
      <Text style={[styles.buttonText, { color: labelColor }]}>{children}</Text>
    </MotionPressable>
  );
}

type LinkButtonProps = {
  href: Href;
  children: string;
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: LucideIconName;
  accessibilityHint?: string;
};

export function LinkButton({
  href,
  children,
  variant = "primary",
  size = "default",
  icon,
  accessibilityHint,
}: LinkButtonProps) {
  const [focused, setFocused] = useState(false);
  const linkStyle = StyleSheet.flatten([
    styles.button,
    buttonVariants[variant],
    size === "compact" && styles.buttonCompact,
    focused && styles.buttonFocused,
    focused && variant === "inverse" && { outlineColor: Colors.light.onInk },
  ]);
  const labelColor = buttonLabelColors[variant].enabled;

  return (
    <Link href={href} asChild style={linkStyle}>
      <MotionPressable
        accessibilityRole="button"
        accessibilityHint={accessibilityHint}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        hitSlop={size === "compact" ? compactHitSlop : undefined}
        android_ripple={{
          color:
            variant === "primary"
              ? Colors.light.rippleOnInk
              : Colors.light.rippleOnSurface,
        }}
      >
        {icon ? (
          <DecorativeIcon
            name={icon}
            color={labelColor}
            size={IconSize.default}
          />
        ) : null}
        <Text style={[styles.buttonText, { color: labelColor }]}>
          {children}
        </Text>
      </MotionPressable>
    </Link>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action = "Add device",
  href = "/devices/add",
}: {
  icon: LucideIconName;
  title: string;
  description: string;
  action?: string | null;
  href?: Href;
}) {
  return (
    <BentoCard gap={0} style={styles.emptyState}>
      <View
        style={styles.emptyIcon}
        aria-hidden
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        <Lucide name={icon} size={24} color={Colors.light.ink} />
      </View>
      <Text style={[Typography.title, styles.emptyTitle]}>{title}</Text>
      <Text style={[Typography.supporting, styles.emptyDescription]}>
        {description}
      </Text>
      {action === null ? null : (
        <View style={styles.emptyAction}>
          <LinkButton href={href} icon="plus">
            {action}
          </LinkButton>
        </View>
      )}
    </BentoCard>
  );
}

export function ErrorState({
  title,
  description,
  retryLabel = "Try again",
  onRetry,
}: {
  title: string;
  description: string;
  retryLabel?: string;
  onRetry: () => void;
}) {
  return (
    <BentoCard gap={0} style={styles.emptyState}>
      <View
        style={styles.emptyIcon}
        aria-hidden
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        <Lucide name="triangle-alert" size={24} color={Colors.light.ink} />
      </View>
      <Text
        accessibilityRole="alert"
        style={[Typography.title, styles.emptyTitle]}
      >
        {title}
      </Text>
      <Text style={[Typography.supporting, styles.emptyDescription]}>
        {description}
      </Text>
      <View style={styles.emptyAction}>
        <Button variant="secondary" icon="rotate-ccw" onPress={onRetry}>
          {retryLabel}
        </Button>
      </View>
    </BentoCard>
  );
}

export type StatusKind =
  | "completed"
  | "pending"
  | "running"
  | "warning"
  | "failed"
  | "online"
  | "offline"
  | "outdated"
  | "unknown"
  | "enabled"
  | "paused"
  | "selected"
  | "simulator";

export const statusIcons: Record<StatusKind, LucideIconName> = {
  completed: "circle-check",
  pending: "clock",
  running: "loader",
  warning: "triangle-alert",
  failed: "circle-x",
  online: "wifi",
  offline: "wifi-off",
  outdated: "clock",
  unknown: "circle-help",
  enabled: "circle-play",
  paused: "circle-pause",
  selected: "check",
  simulator: "flask-conical",
};

export function StatusLabel({
  kind,
  children,
}: {
  kind: StatusKind;
  children: string;
}) {
  return (
    <View style={styles.statusLabel}>
      <DecorativeIcon
        name={statusIcons[kind]}
        color={Colors.light.ink}
        size={IconSize.small}
      />
      <Text style={styles.statusText}>{children}</Text>
    </View>
  );
}

export function StatusIcon({
  kind,
  accessibilityLabel,
}: {
  kind: StatusKind;
  accessibilityLabel: string;
}) {
  return (
    <View
      accessible
      accessibilityRole="image"
      accessibilityLabel={accessibilityLabel}
      style={styles.statusIcon}
    >
      <Lucide
        name={statusIcons[kind]}
        size={IconSize.default}
        color={Colors.light.ink}
      />
    </View>
  );
}

type TextFieldProps = Omit<
  TextInputProps,
  | "accessibilityHint"
  | "accessibilityLabel"
  | "accessibilityLabelledBy"
  | "accessibilityState"
  | "editable"
> & {
  label: string;
  hint?: string;
  error?: string;
  suffix?: string;
  disabled?: boolean;
};

export function TextField({
  label,
  hint,
  error,
  suffix,
  disabled = false,
  style,
  onFocus,
  onBlur,
  ...inputProps
}: TextFieldProps) {
  const [focused, setFocused] = useState(false);
  const id = useId();
  const handleFocus: NonNullable<TextInputProps["onFocus"]> = (event) => {
    setFocused(true);
    onFocus?.(event);
  };
  const handleBlur: NonNullable<TextInputProps["onBlur"]> = (event) => {
    setFocused(false);
    onBlur?.(event);
  };

  return (
    <View style={styles.field}>
      <Text
        nativeID={id}
        style={[styles.fieldLabel, disabled && styles.fieldLabelDisabled]}
      >
        {label}
      </Text>
      <View
        style={[
          styles.inputBox,
          (focused || error) && styles.inputBoxStrong,
          disabled && styles.inputBoxDisabled,
        ]}
      >
        <TextInput
          {...inputProps}
          accessibilityLabel={
            Platform.OS === "android"
              ? undefined
              : error
                ? label + ". Error: " + error
                : label
          }
          accessibilityLabelledBy={
            Platform.OS === "android"
              ? error
                ? [id, id + "-error"]
                : id
              : undefined
          }
          accessibilityHint={hint}
          accessibilityState={{ disabled }}
          editable={!disabled}
          onFocus={handleFocus}
          onBlur={handleBlur}
          placeholderTextColor={Colors.light.textTertiary}
          selectionColor={Colors.light.ink}
          style={[styles.input, disabled && styles.inputDisabled, style]}
        />
        {suffix ? <Text style={styles.inputSuffix}>{suffix}</Text> : null}
      </View>
      {hint ? (
        <Text style={[styles.fieldHint, disabled && styles.fieldHintDisabled]}>
          {hint}
        </Text>
      ) : null}
      {error ? (
        <View style={styles.fieldError}>
          <View style={styles.fieldErrorIcon}>
            <DecorativeIcon
              name="circle-x"
              color={Colors.light.ink}
              size={IconSize.small}
            />
          </View>
          <Text
            nativeID={id + "-error"}
            accessibilityLabel={"Error: " + error}
            style={styles.fieldErrorText}
          >
            {error}
          </Text>
        </View>
      ) : null}
    </View>
  );
}

export function IconButton({
  icon,
  accessibilityLabel,
  onPress,
  disabled = false,
  size = IconSize.default,
  radius = Radii.control,
  color = Colors.light.ink,
  badge = false,
  outlined = false,
}: {
  icon: LucideIconName;
  accessibilityLabel: string;
  onPress?: () => void;
  disabled?: boolean;
  size?: number;
  radius?: number;
  color?: string;
  badge?: boolean;
  outlined?: boolean;
}) {
  return (
    <MotionPressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      android_ripple={ripple}
      style={[
        styles.iconButton,
        { borderRadius: radius },
        outlined && {
          borderWidth: 1,
          borderColor: Colors.light.border,
          backgroundColor: Colors.light.surface,
        },
        disabled && styles.disabled,
      ]}
    >
      <DecorativeIcon name={icon} color={color} size={size} />
      {badge ? <View style={styles.iconButtonBadge} /> : null}
    </MotionPressable>
  );
}

export function Fab({
  icon,
  accessibilityLabel,
  accessibilityHint,
  onPress,
  disabled = false,
}: {
  icon: LucideIconName;
  accessibilityLabel: string;
  accessibilityHint?: string;
  onPress: () => void;
  disabled?: boolean;
}) {
  return (
    <MotionPressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityHint={accessibilityHint}
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      android_ripple={{ color: Colors.light.rippleOnInk }}
      style={[styles.fab, disabled && styles.fabDisabled]}
    >
      <DecorativeIcon
        name={icon}
        color={disabled ? Colors.light.disabledText : Colors.light.onInk}
        size={IconSize.nav}
      />
    </MotionPressable>
  );
}

export function DropdownPill({
  value,
  accessibilityLabel,
  onPress,
}: {
  value: string;
  accessibilityLabel: string;
  onPress: () => void;
}) {
  return (
    <MotionPressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      onPress={onPress}
      android_ripple={ripple}
      style={styles.dropdownTarget}
    >
      <View style={styles.dropdownPill}>
        <Text style={Typography.pill}>{value}</Text>
        <DecorativeIcon
          name="chevron-down"
          color={Colors.light.ink}
          size={IconSize.small}
        />
      </View>
    </MotionPressable>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  accessibilityLabel,
}: {
  options: readonly { value: T; label: string; disabled?: boolean }[];
  value: T;
  onChange: (value: T) => void;
  accessibilityLabel: string;
}) {
  const { width, fontScale } = useWindowDimensions();
  const stacked = width < 360 || fontScale >= 1.3;
  return (
    <View
      accessibilityRole="radiogroup"
      accessibilityLabel={accessibilityLabel}
      style={[styles.segmentedTrack, stacked && styles.segmentedStacked]}
    >
      {options.map((option) => {
        const checked = option.value === value;
        const disabled = option.disabled === true;
        return (
          <Pressable
            key={option.value}
            accessibilityRole="radio"
            accessibilityState={{ checked, disabled }}
            aria-checked={checked}
            disabled={disabled}
            onPress={() => onChange(option.value)}
            hitSlop={stacked ? undefined : compactHitSlop}
            android_ripple={ripple}
            style={({ pressed }) => [
              styles.segment,
              stacked && styles.segmentStacked,
              checked && styles.segmentSelected,
              pressed && styles.buttonPressed,
            ]}
          >
            <Text
              style={[
                styles.segmentLabel,
                checked && styles.onInkText,
                disabled && styles.segmentLabelDisabled,
              ]}
            >
              {option.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Chip({
  label,
  selected,
  onPress,
  role = "checkbox",
  accessibilityLabel,
  compact = false,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
  role?: "radio" | "checkbox";
  accessibilityLabel?: string;
  /** A 40 px circle for a one-letter label; selection is shown by fill only. */
  compact?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole={role}
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ checked: selected }}
      aria-checked={selected}
      onPress={onPress}
      hitSlop={compact ? 4 : compactHitSlop}
      android_ripple={ripple}
      style={({ pressed }) => [
        styles.chip,
        selected && styles.chipSelected,
        compact && styles.chipCompact,
        pressed && styles.buttonPressed,
      ]}
    >
      {selected && !compact ? (
        <DecorativeIcon
          name="check"
          color={Colors.light.onInk}
          size={IconSize.small}
        />
      ) : null}
      <Text style={[styles.chipLabel, selected && styles.onInkText]}>
        {label}
      </Text>
    </Pressable>
  );
}

type ToggleProps = {
  value: boolean;
  onValueChange: (next: boolean) => void;
  accessibilityLabel: string;
  accessibilityHint?: string;
  busy?: boolean;
  disabled?: boolean;
};

function AnimatedPendingWave() {
  const phase = useSkeletonPulse();
  return (
    <View style={styles.pendingWave}>
      {[0, 1, 2].map((index) => (
        <Animated.View
          key={index}
          style={[
            styles.pendingWaveBar,
            {
              transform: [
                {
                  translateY: phase.interpolate({
                    inputRange: [0.5, 0.75, 1],
                    outputRange: index === 1 ? [2, -2, 2] : [-2, 2, -2],
                  }),
                },
              ],
            },
          ]}
        />
      ))}
    </View>
  );
}
function PendingWave() {
  const reduced = useReducedMotion();
  const focused = useIsFocused();
  return focused && !reduced ? (
    <AnimatedPendingWave />
  ) : (
    <View style={styles.pendingWave}>
      {[0, 1, 2].map((index) => (
        <View key={index} style={styles.pendingWaveBar} />
      ))}
    </View>
  );
}

export function Toggle({
  value,
  onValueChange,
  accessibilityLabel,
  accessibilityHint,
  busy = false,
  disabled = false,
}: ToggleProps) {
  const reduced = useReducedMotion();
  const progress = useMotionValue(value ? 1 : 0, Motion.selection);
  return (
    <Pressable
      accessibilityRole="switch"
      accessibilityLabel={accessibilityLabel}
      accessibilityHint={accessibilityHint}
      accessibilityState={{ checked: value, disabled: disabled || busy, busy }}
      aria-checked={value}
      aria-busy={busy}
      disabled={disabled || busy}
      onPress={() => {
        if (!busy && !disabled) onValueChange(!value);
      }}
      style={[styles.toggle, disabled && styles.disabled]}
    >
      <View style={styles.toggleTrack}>
        <Animated.View
          pointerEvents="none"
          style={[
            StyleSheet.absoluteFill,
            {
              borderRadius: Radii.pill,
              backgroundColor: Colors.light.ink,
              opacity: busy ? 0 : reduced ? Number(value) : progress,
            },
          ]}
        />
        {busy ? (
          <PendingWave />
        ) : (
          <Animated.View
            style={[
              styles.toggleThumb,
              {
                transform: [
                  {
                    translateX: reduced
                      ? value
                        ? 20
                        : 0
                      : progress.interpolate({
                          inputRange: [0, 1],
                          outputRange: [0, 20],
                        }),
                  },
                ],
              },
            ]}
          />
        )}
      </View>
    </Pressable>
  );
}

export function SwitchRow({
  label,
  description,
  value,
  onValueChange,
  disabled,
}: Omit<ToggleProps, "accessibilityLabel"> & {
  label: string;
  description?: string;
}) {
  return (
    <View style={styles.switchRow}>
      <View style={styles.textColumn}>
        <Text style={Typography.listTitle}>{label}</Text>
        {description ? (
          <Text style={Typography.supporting}>{description}</Text>
        ) : null}
      </View>
      <Toggle
        value={value}
        onValueChange={onValueChange}
        accessibilityLabel={label}
        disabled={disabled}
      />
    </View>
  );
}

type NoticeTone = "info" | "pending" | "warning" | "error";

const noticeIcons: Record<NoticeTone, LucideIconName> = {
  info: "info",
  pending: "clock",
  warning: "triangle-alert",
  error: "circle-x",
};

export function Notice({
  tone,
  title,
  children,
  actions,
}: {
  tone: NoticeTone;
  title?: string;
  children: string;
  actions?: ReactNode;
}) {
  const strong = tone === "warning" || tone === "error";
  return (
    <Animated.View
      accessibilityRole={strong ? "alert" : undefined}
      style={styles.notice}
    >
      {/* Centres the 20 px icon on the 24 px title line. */}
      <View style={title ? styles.noticeIconTitled : undefined}>
        <DecorativeIcon
          name={noticeIcons[tone]}
          color={strong ? Colors.light.ink : Colors.light.textSecondary}
          size={IconSize.default}
        />
      </View>
      <View style={styles.noticeText}>
        {title ? <Text style={Typography.cardTitle}>{title}</Text> : null}
        <Text style={strong ? styles.noticeBodyStrong : styles.noticeBody}>
          {children}
        </Text>
        {actions ? <View style={styles.noticeActions}>{actions}</View> : null}
      </View>
    </Animated.View>
  );
}

type ListRowProps = {
  revealKey?: string;
  icon?: LucideIconName;
  title: string;
  meta?: string;
  stackMeta?: boolean;
  compact?: boolean;
  lines?: (string | null | undefined | false)[];
  footer?: ReactNode;
  trailing?: "chevron" | ReactNode;
  trailingAction?: ReactNode;
  align?: "start" | "center";
  divider?: boolean;
  onPress?: () => void;
  disabled?: boolean;
  accessibilityLabel?: string;
  accessibilityHint?: string;
  expanded?: boolean;
};

export function ListRow({
  revealKey,
  icon,
  title,
  meta,
  stackMeta = false,
  compact = false,
  lines,
  footer,
  trailing,
  trailingAction,
  align = "start",
  divider = false,
  onPress,
  disabled = false,
  accessibilityLabel,
  accessibilityHint,
  expanded,
}: ListRowProps) {
  const reveal = (row: ReactNode) =>
    revealKey ? (
      <MotionSection key={revealKey} revealKey={revealKey}>
        {row}
      </MotionSection>
    ) : (
      row
    );
  const rowStyle = [
    styles.listRow,
    compact && styles.activityRow,
    align === "center" && styles.listRowCentered,
    divider && styles.divider,
    disabled && styles.disabled,
  ];
  const content = (
    <>
      {icon ? (
        <View style={[styles.iconWell, compact && styles.activityIconWell]}>
          <DecorativeIcon
            name={icon}
            color={Colors.light.ink}
            size={IconSize.default}
          />
        </View>
      ) : null}
      <View style={styles.textColumn}>
        <View
          style={[styles.listTitleRow, stackMeta && styles.listTitleStacked]}
        >
          <Text
            style={[styles.listRowTitle, compact && Typography.activityTitle]}
          >
            {title}
          </Text>
          {meta ? (
            <Text
              style={[styles.listMeta, compact && Typography.activityMetadata]}
            >
              {meta}
            </Text>
          ) : null}
        </View>
        {lines?.map((line, index) =>
          line ? (
            <Text key={index} style={Typography.supporting}>
              {line}
            </Text>
          ) : null,
        )}
        {footer ? <View style={styles.listFooter}>{footer}</View> : null}
      </View>
      {trailing === "chevron" ? (
        <View style={styles.selfCentered}>
          <DecorativeIcon
            name="chevron-right"
            color={Colors.light.textTertiary}
            size={IconSize.default}
          />
        </View>
      ) : (
        trailing
      )}
    </>
  );

  if (!onPress) {
    return reveal(
      <View accessibilityLabel={accessibilityLabel} style={rowStyle}>
        {content}
        {trailingAction}
      </View>,
    );
  }
  const main = (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityHint={accessibilityHint}
      accessibilityState={{
        disabled,
        ...(expanded === undefined ? {} : { expanded }),
      }}
      aria-expanded={expanded}
      disabled={disabled}
      onPress={onPress}
      android_ripple={ripple}
      style={({ pressed }) => [
        trailingAction
          ? [
              styles.listRow,
              compact && styles.activityRow,
              styles.listRowMain,
              align === "center" && styles.listRowCentered,
            ]
          : rowStyle,
        pressed && styles.buttonPressed,
      ]}
    >
      {content}
    </Pressable>
  );
  return reveal(
    trailingAction ? (
      <View style={[rowStyle, styles.listRowWithAction]}>
        {main}
        <View style={styles.listRowAction}>{trailingAction}</View>
      </View>
    ) : (
      main
    ),
  );
}

export function KeyValue({
  label,
  value,
  divider = false,
  stacked = false,
  selectable,
}: {
  label: string;
  value: string | ReactNode;
  divider?: boolean;
  stacked?: boolean;
  selectable?: boolean;
}) {
  const { width, fontScale } = useWindowDimensions();
  const reflow = stacked || width < 360 || fontScale > 1.3;
  const text = typeof value === "string";
  return (
    <View
      accessible={text}
      accessibilityLabel={text ? label + ", " + value : undefined}
      style={[
        styles.keyValue,
        !text && styles.keyValueNode,
        reflow && styles.keyValueStacked,
        divider && styles.divider,
      ]}
    >
      <Text style={Typography.supporting}>{label}</Text>
      {text ? (
        <Text
          selectable={selectable}
          style={[styles.keyValueText, reflow && styles.keyValueTextStacked]}
        >
          {value}
        </Text>
      ) : (
        value
      )}
    </View>
  );
}

export function SectionHeader({
  title,
  action,
}: {
  title: string;
  action?: { label: string; onPress: () => void };
}) {
  return (
    <View style={styles.sectionHeader}>
      <Text
        accessibilityRole="header"
        style={[Typography.cardTitle, styles.sectionTitle]}
      >
        {title}
      </Text>
      {action ? (
        <Pressable
          accessibilityRole="button"
          onPress={action.onPress}
          android_ripple={ripple}
          style={({ pressed }) => [
            styles.sectionAction,
            pressed && styles.buttonPressed,
          ]}
        >
          <Text style={styles.sectionActionLabel}>{action.label}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

/** One compact list presentation; full outcome/request facts remain available to AT and details. */
export function FeedingRow({
  record,
  timeText,
  simulated,
  revealKey,
  divider,
  onPress,
}: {
  record: HistoryRecord;
  timeText: string;
  simulated: boolean;
  revealKey?: string;
  divider?: boolean;
  onPress: () => void;
}) {
  const title =
    record.source === "scheduled" ? "Scheduled feeding" : "Manual feeding";
  const requested = record.targets
    .map(
      (target) =>
        `Nozzle ${target.nozzle_number} · ${target.dose.mode === "grams" ? target.dose.amount_g + " g" : "Portion " + target.dose.fixed_portion_id} requested`,
    )
    .join(". ");
  return (
    <ListRow
      revealKey={revealKey}
      icon={statusIcons[statusKind(record.status)]}
      title={title}
      meta={timeText}
      stackMeta
      compact
      divider={divider}
      trailing="chevron"
      onPress={onPress}
      accessibilityLabel={`${title}. ${timeText}. ${feedingSummary(record, simulated)}. ${requested}. Opens feeding details.`}
    />
  );
}

export function Stat({
  icon,
  label,
  value,
  visualValue,
  unit,
  captions,
  children,
  onPress,
  accessibilityLabel,
  style,
  centered = false,
}: {
  centered?: boolean;
  icon: LucideIconName;
  label: string;
  value: string;
  visualValue?: ReactNode;
  unit?: string;
  captions?: (string | null | undefined | false)[];
  children?: ReactNode;
  onPress?: () => void;
  accessibilityLabel?: string;
  style?: StyleProp<ViewStyle>;
}) {
  const content = (
    <>
      <View style={styles.statHeader}>
        <DecorativeIcon
          name={icon}
          color={Colors.light.textTertiary}
          size={IconSize.default}
        />
        <Text style={styles.statLabel}>{label}</Text>
      </View>
      <View
        style={[styles.statValueRow, centered && { justifyContent: "center" }]}
      >
        <Text accessibilityLabel={value} style={Typography.reading}>
          {visualValue ?? value}
        </Text>
        {unit ? <Text style={Typography.unit}>{unit}</Text> : null}
      </View>
      {children ? <View style={styles.statSection}>{children}</View> : null}
      {captions
        ?.filter((caption) => Boolean(caption))
        .map((caption, index) => (
          <Text
            key={index}
            style={[
              Typography.supporting,
              index === 0 ? styles.statSection : styles.statCaptionNext,
              centered && { textAlign: "center" },
            ]}
          >
            {caption}
          </Text>
        ))}
    </>
  );

  if (!onPress) {
    return (
      <View
        accessibilityLabel={accessibilityLabel}
        style={[styles.stat, style]}
      >
        {content}
      </View>
    );
  }
  return (
    <Pressable
      accessibilityRole="link"
      accessibilityLabel={accessibilityLabel}
      onPress={onPress}
      android_ripple={ripple}
      style={({ pressed }) => [
        styles.stat,
        style,
        pressed && styles.buttonPressed,
      ]}
    >
      {content}
    </Pressable>
  );
}

export function ProgressBar({
  value,
  accessibilityLabel,
  accessibilityText,
  animated = true,
  scope = "feed-meter",
  tone = "light",
}: {
  value: number;
  accessibilityLabel: string;
  accessibilityText: string;
  animated?: boolean;
  scope?: string;
  tone?: "light" | "dark";
}) {
  const progress = useEntryProgress(value, animated, scope, 800);
  return (
    <View
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel={accessibilityLabel}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
      aria-valuetext={accessibilityText}
      accessibilityValue={{
        min: 0,
        max: 100,
        now: value,
        text: accessibilityText,
      }}
      style={[
        styles.progressTrack,
        tone === "dark" && styles.progressTrackDark,
      ]}
    >
      <Animated.View
        style={[
          styles.progressFill,
          {
            width: `${value * progress}%`,
          },
          tone === "dark" && styles.progressFillDark,
        ]}
      />
    </View>
  );
}

export function Skeleton({
  height,
  width = "100%",
}: {
  height: number;
  width?: DimensionValue;
}) {
  const opacity = useSkeletonPulse();
  return (
    <Animated.View
      aria-hidden
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={[styles.skeleton, { height, width, opacity }]}
    />
  );
}

export function Sheet({
  visible,
  title,
  onClose,
  children,
  footer,
  headerAction,
  bodyMaxHeight,
  route = false,
}: {
  visible: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  headerAction?: ReactNode;
  /** Caps the height of the content; the body scrolls beyond it. */
  bodyMaxHeight?: number;
  route?: boolean;
}) {
  const insets = useSafeAreaInsets();
  const { height } = useWindowDimensions();
  const paddingTop = Math.max(16, insets.top + 8);
  const bodyPaddingBottom = footer ? 16 : 24 + insets.bottom;

  const preference = useReducedMotion();
  const focused = useIsFocused();
  const reduced = preference || !focused;
  const [dismissed, setDismissed] = useState(false);
  const [rendered, setRendered] = useState(visible);
  const pendingRemoval = useRef<(() => void) | null>(null);
  const [scrim] = useState(() => new Animated.Value(visible ? 1 : 0));
  const [visibility] = useState(() => new Animated.Value(visible ? 1 : 0));
  const [translateY] = useState(() => new Animated.Value(0));
  const onCloseRef = useRef(onClose);
  const closing = useRef(false);
  const handlePanned = useRef(false);
  const notified = useRef(false);
  const reducedRef = useRef(reduced);
  useEffect(() => {
    onCloseRef.current = onClose;
    reducedRef.current = reduced;
  });

  const close = useCallback(() => {
    if (closing.current || !visible) return;
    closing.current = true;
    translateY.stopAnimation();
    const finish = () => {
      if (notified.current) return;
      notified.current = true;
      if (route) setDismissed(true);
      else onCloseRef.current();
    };
    scrim.stopAnimation();
    if (reduced) {
      scrim.setValue(0);
      visibility.stopAnimation();
      visibility.setValue(0);
      finish();
      return;
    }
    Animated.timing(scrim, {
      toValue: 0,
      duration: Motion.scrim,
      useNativeDriver: Platform.OS !== "web",
      isInteraction: false,
    }).start();
    Animated.timing(visibility, {
      toValue: 0,
      duration: 260,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: Platform.OS !== "web",
      isInteraction: false,
    }).start(({ finished }) => {
      if (finished) finish();
    });
  }, [reduced, visibility, scrim, translateY, route, visible]);
  const requestClose = () => {
    if (Keyboard.isVisible()) Keyboard.dismiss();
    else close();
  };
  const heading = useRef<React.ComponentRef<typeof Text>>(null);
  usePreventRemove(route && visible && !dismissed, ({ repeat }) => {
    pendingRemoval.current ??= repeat;
    close();
  });
  useEffect(() => {
    if (!dismissed) return;
    const repeat = pendingRemoval.current;
    pendingRemoval.current = null;
    if (repeat) repeat();
    else onCloseRef.current();
  }, [dismissed]);
  const closeRef = useRef(close);
  useEffect(() => {
    closeRef.current = close;
  }, [close]);
  // The controlled native modal must outlive its closing animation.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    visibility.stopAnimation();
    scrim.stopAnimation();
    const completedClose = !visible && notified.current;
    if (!visible) {
      closing.current = false;
      notified.current = false;
      setDismissed(false);
    }
    if (completedClose) {
      visibility.setValue(0);
      scrim.setValue(0);
      setRendered(false);
      return;
    }
    if (reduced && closing.current && visible) {
      visibility.setValue(0);
      scrim.setValue(0);
      translateY.stopAnimation();
      translateY.setValue(0);
      if (!notified.current) {
        notified.current = true;
        if (route) setDismissed(true);
        else onCloseRef.current();
      }
      return;
    }
    if (visible) {
      closing.current = false;
      setRendered(true);
      translateY.stopAnimation();
      translateY.setValue(0);
      if (!reduced) {
        visibility.setValue(0);
        scrim.setValue(0);
      }
    }
    if (reduced) {
      visibility.setValue(visible ? 1 : 0);
      scrim.setValue(visible ? 1 : 0);
      if (!visible) setRendered(false);
    } else {
      Animated.timing(scrim, {
        toValue: visible ? 1 : 0,
        duration: Motion.scrim,
        useNativeDriver: Platform.OS !== "web",
        isInteraction: false,
      }).start();
      Animated.timing(visibility, {
        toValue: visible ? 1 : 0,
        duration: Motion.sheet,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: Platform.OS !== "web",
        isInteraction: false,
      }).start(({ finished }) => {
        if (finished && !visible) setRendered(false);
      });
    }
    return () => {
      visibility.stopAnimation();
      scrim.stopAnimation();
    };
  }, [visible, reduced, visibility, scrim, translateY, route]);
  /* eslint-enable react-hooks/set-state-in-effect */
  useEffect(() => () => translateY.stopAnimation(), [translateY]);
  // Created once: replacing the responder during a drag would drop the gesture.
  /* eslint-disable react-hooks/refs -- onCloseRef is read only when a drag is released, never during render. */
  const [pan] = useState(() => {
    const springBack = () => {
      if (closing.current) return;
      if (reducedRef.current) {
        translateY.setValue(0);
        return;
      }
      Animated.spring(translateY, {
        toValue: 0,
        stiffness: 1000,
        damping: 64,
        mass: 1,
        overshootClamping: true,
        restDisplacementThreshold: 0.5,
        restSpeedThreshold: 5,
        useNativeDriver: Platform.OS !== "web",
        isInteraction: false,
      }).start();
    };
    return PanResponder.create({
      onMoveShouldSetPanResponder: (_, { dx, dy }) =>
        !closing.current && dy > 6 && dy > Math.abs(dx),
      onPanResponderGrant: () => {
        handlePanned.current = true;
        translateY.stopAnimation();
        visibility.stopAnimation();
        scrim.stopAnimation();
        visibility.setValue(1);
        scrim.setValue(1);
      },
      onPanResponderMove: (_, { dy }) => {
        if (!closing.current) translateY.setValue(Math.max(0, dy));
      },
      onPanResponderRelease: (_, { dy, vy }) => {
        if (closing.current) return;
        if (dy > 80 || vy > 0.5) closeRef.current();
        else springBack();
      },
      onPanResponderTerminate: springBack,
    });
  });
  /* eslint-enable react-hooks/refs */

  return (
    <Modal
      visible={rendered && focused}
      transparent
      animationType="none"
      onRequestClose={requestClose}
      onShow={() => {
        if (Platform.OS !== "web" && heading.current)
          AccessibilityInfo.sendAccessibilityEvent(heading.current, "focus");
      }}
    >
      <KeyboardAvoidingView
        behavior="padding"
        enabled={Platform.OS !== "web"}
        style={[styles.sheetScrim, { paddingTop }]}
      >
        <View
          aria-hidden
          accessible={false}
          accessibilityElementsHidden
          importantForAccessibility="no-hide-descendants"
          onStartShouldSetResponder={() => true}
          onResponderRelease={requestClose}
          style={StyleSheet.absoluteFill}
        >
          <Animated.View
            pointerEvents="none"
            style={[
              StyleSheet.absoluteFill,
              { backgroundColor: Colors.light.scrim, opacity: scrim },
            ]}
          />
        </View>
        <Animated.View
          accessibilityViewIsModal
          style={[
            styles.sheet,
            {
              maxHeight: Math.max(1, height - paddingTop),
              transform: [
                {
                  translateY: reduced
                    ? translateY
                    : Animated.add(
                        translateY,
                        visibility.interpolate({
                          inputRange: [0, 1],
                          outputRange: [height, 0],
                        }),
                      ),
                },
              ],
            },
          ]}
        >
          <View {...pan.panHandlers}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Close"
              onPressIn={() => {
                handlePanned.current = false;
              }}
              onPress={(event) => {
                // Web semantic clicks have detail=0; native topClick has no touch coordinates.
                const semantic =
                  Platform.OS === "web"
                    ? "detail" in event.nativeEvent &&
                      event.nativeEvent.detail === 0
                    : !("locationX" in event.nativeEvent);
                const panned = handlePanned.current;
                handlePanned.current = false;
                if (!panned || semantic) close();
              }}
              onAccessibilityTap={close}
              hitSlop={{ top: 8, bottom: 8 }}
              style={styles.sheetHandleArea}
            >
              <View style={styles.sheetHandle} />
            </Pressable>
            <View style={styles.sheetHeader}>
              <Text
                ref={heading}
                accessible
                accessibilityRole="header"
                style={styles.sheetTitle}
              >
                {title}
              </Text>
              {headerAction}
            </View>
          </View>
          <MotionScrollView
            initialStatic
            style={[
              styles.sheetScroll,
              bodyMaxHeight !== undefined && {
                maxHeight:
                  bodyMaxHeight +
                  styles.sheetBody.paddingTop +
                  bodyPaddingBottom,
              },
            ]}
            contentStyle={[
              styles.sheetBody,
              { paddingBottom: bodyPaddingBottom },
            ]}
            keyboardShouldPersistTaps="handled"
          >
            {children}
          </MotionScrollView>
          {footer ? (
            <View
              style={[
                styles.sheetFooter,
                { paddingBottom: 24 + insets.bottom },
              ]}
            >
              {footer}
            </View>
          ) : null}
        </Animated.View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

function DecorativeIcon({
  name,
  color,
  size,
}: {
  name: LucideIconName;
  color: string;
  size: number;
}) {
  return (
    <View
      aria-hidden
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <Lucide name={name} color={color} size={size} />
    </View>
  );
}

const cardTones = StyleSheet.create({
  default: {
    backgroundColor: Colors.light.surface,
    borderColor: Colors.light.border,
    borderWidth: 1,
  },
  muted: {
    backgroundColor: Colors.light.surfaceMuted,
  },
  inverse: {
    backgroundColor: Colors.light.ink,
  },
});

const compactHitSlop = { top: 4, bottom: 4 };

const ripple = { color: Colors.light.rippleOnSurface };

const buttonLabelColors = {
  primary: { enabled: Colors.light.onInk, disabled: Colors.light.disabledText },
  secondary: { enabled: Colors.light.ink, disabled: Colors.light.disabledText },
  text: { enabled: Colors.light.ink, disabled: Colors.light.disabledText },
  inverse: {
    enabled: Colors.light.ink,
    disabled: Colors.light.onInkSecondary,
  },
} as const;

const buttonVariants = StyleSheet.create({
  primary: {
    backgroundColor: Colors.light.ink,
    paddingVertical: 14,
    paddingHorizontal: Spacing.three,
  },
  secondary: {
    backgroundColor: Colors.light.surface,
    borderColor: Colors.light.controlBorder,
    borderWidth: 1,
    paddingVertical: 13,
    paddingHorizontal: Spacing.three,
  },
  text: {
    backgroundColor: "transparent",
    paddingVertical: 14,
    paddingHorizontal: 12,
    width: "auto",
    alignSelf: "flex-start",
  },
  inverse: {
    backgroundColor: Colors.light.surface,
    paddingVertical: 14,
    paddingHorizontal: Spacing.three,
  },
});

const buttonDisabledVariants = StyleSheet.create({
  primary: {
    backgroundColor: Colors.light.disabledBackground,
  },
  secondary: {
    borderColor: Colors.light.border,
  },
  text: {},
  inverse: {
    backgroundColor: Colors.light.inverseDisabledBackground,
  },
});

const styles = StyleSheet.create({
  card: {
    width: "100%",
    borderRadius: Radii.card,
    padding: Spacing.card,
  },
  cardFlush: {
    padding: 0,
    gap: 0,
    overflow: "hidden",
  },
  button: {
    width: "100%",
    minHeight: ControlSize.minimumTarget,
    minWidth: ControlSize.minimumTarget,
    alignItems: "center",
    justifyContent: "center",
    flexDirection: "row",
    gap: Spacing.two,
    borderRadius: Radii.control,
  },
  buttonCompact: {
    minHeight: ControlSize.compact,
    paddingVertical: 9,
    paddingLeft: 12,
    paddingRight: 14,
    gap: 6,
    width: "auto",
    alignSelf: "flex-start",
  },
  buttonFocused: {
    outlineColor: Colors.light.ink,
    outlineWidth: 2,
    outlineStyle: "solid",
    outlineOffset: 2,
  },
  buttonPressed: {
    opacity: 0.72,
  },
  buttonText: {
    ...Typography.button,
    textAlign: "center",
    flexShrink: 1,
  },
  emptyState: {
    paddingVertical: Spacing.five,
    paddingHorizontal: Spacing.four,
    alignItems: "center",
  },
  emptyIcon: {
    width: 56,
    height: 56,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: Colors.light.surfaceMuted,
    borderRadius: Radii.pill,
  },
  emptyTitle: {
    textAlign: "center",
    marginTop: Spacing.three,
  },
  emptyDescription: {
    textAlign: "center",
    marginTop: Spacing.one,
  },
  emptyAction: {
    alignSelf: "stretch",
    marginTop: Spacing.four,
  },
  disabled: {
    opacity: 0.5,
  },
  divider: {
    borderTopWidth: 1,
    borderTopColor: Colors.light.border,
  },
  onInkText: {
    color: Colors.light.onInk,
  },
  textColumn: {
    flex: 1,
    minWidth: 0,
  },
  selfCentered: {
    alignSelf: "center",
  },
  iconButton: {
    width: ControlSize.minimumTarget,
    height: ControlSize.minimumTarget,
    alignItems: "center",
    justifyContent: "center",
  },
  iconButtonBadge: {
    position: "absolute",
    top: 8,
    right: 8,
    width: 12,
    height: 12,
    borderRadius: Radii.pill,
    borderWidth: 2,
    borderColor: Colors.light.background,
    backgroundColor: Colors.light.ink,
  },
  fab: {
    width: 56,
    height: 56,
    borderRadius: Radii.pill,
    overflow: "hidden",
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: Colors.light.ink,
  },
  fabDisabled: {
    backgroundColor: Colors.light.disabledBackground,
  },
  dropdownTarget: {
    minWidth: ControlSize.minimumTarget,
    minHeight: ControlSize.minimumTarget,
    justifyContent: "center",
  },
  dropdownPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.one,
    minHeight: ControlSize.pill,
    paddingVertical: 6,
    paddingLeft: 12,
    paddingRight: Spacing.two,
    borderRadius: Radii.pill,
    backgroundColor: Colors.light.surfaceMuted,
  },
  segmentedTrack: {
    flexDirection: "row",
    padding: 4,
    backgroundColor: Colors.light.surfaceMuted,
    borderRadius: Radii.control,
  },
  segmentedStacked: { flexDirection: "column" },
  segmentStacked: { flex: 0, minHeight: ControlSize.minimumTarget },
  segment: {
    flex: 1,
    minWidth: 0,
    minHeight: ControlSize.compact,
    paddingVertical: 10,
    paddingHorizontal: 8,
    borderRadius: Radii.segment,
    alignItems: "center",
    justifyContent: "center",
  },
  segmentSelected: {
    backgroundColor: Colors.light.ink,
  },
  segmentLabel: {
    ...Typography.button,
    maxWidth: "100%",
    textAlign: "center",
    color: Colors.light.textSecondary,
  },
  segmentLabelDisabled: {
    color: Colors.light.controlBorder,
  },
  chip: {
    minHeight: ControlSize.compact,
    paddingVertical: 9,
    paddingHorizontal: 16,
    borderRadius: Radii.pill,
    backgroundColor: Colors.light.surface,
    borderWidth: 1,
    borderColor: Colors.light.controlBorder,
    alignItems: "center",
    justifyContent: "center",
  },
  chipSelected: {
    paddingVertical: 10,
    paddingLeft: 12,
    paddingRight: 16,
    backgroundColor: Colors.light.ink,
    borderWidth: 0,
    flexDirection: "row",
    gap: 6,
  },
  chipCompact: {
    width: ControlSize.compact,
    height: ControlSize.compact,
    paddingVertical: 0,
    paddingHorizontal: 0,
    paddingLeft: 0,
    paddingRight: 0,
  },
  chipLabel: {
    fontFamily: InterFamilies.semibold,
    fontSize: 14,
    lineHeight: 20,
    color: Colors.light.ink,
  },
  toggle: {
    width: 52,
    height: ControlSize.minimumTarget,
    justifyContent: "center",
  },
  pendingWave: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 4,
  },
  pendingWaveBar: {
    width: 4,
    height: 10,
    borderRadius: 2,
    backgroundColor: Colors.light.textSecondary,
  },
  toggleTrack: {
    width: 52,
    height: 32,
    padding: 4,
    borderRadius: Radii.pill,
    flexDirection: "row",
    justifyContent: "flex-start",
    backgroundColor: Colors.light.controlBorder,
  },
  toggleTrackOn: {
    justifyContent: "flex-end",
    backgroundColor: Colors.light.ink,
  },
  toggleThumb: {
    width: 24,
    height: 24,
    borderRadius: Radii.pill,
    backgroundColor: Colors.light.surface,
  },
  switchRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 12,
    minHeight: 56,
  },
  notice: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 12,
    paddingVertical: 12,
    paddingHorizontal: 16,
    borderRadius: Radii.control,
    backgroundColor: Colors.light.surfaceMuted,
  },
  noticeIconTitled: {
    marginTop: Spacing.half,
  },
  noticeText: {
    flex: 1,
    minWidth: 0,
    gap: 4,
  },
  noticeBody: {
    ...Typography.supporting,
    color: Colors.light.textSecondary,
  },
  noticeBodyStrong: {
    ...Typography.label,
    color: Colors.light.ink,
  },
  noticeActions: {
    marginTop: 8,
    gap: 8,
  },
  listRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 12,
    padding: 16,
  },
  activityRow: {
    minHeight: ControlSize.minimumTarget,
    paddingVertical: 12,
    gap: Spacing.two,
  },
  activityIconWell: {
    width: ControlSize.activityIconWell,
    height: ControlSize.activityIconWell,
  },
  listRowCentered: {
    alignItems: "center",
  },
  listRowWithAction: { padding: 0, gap: 0 },
  listRowMain: { flex: 1, minWidth: 0, alignSelf: "stretch", paddingRight: 12 },
  listRowAction: { alignSelf: "center", paddingRight: 16, paddingVertical: 16 },
  iconWell: {
    width: ControlSize.iconWell,
    height: ControlSize.iconWell,
    borderRadius: Radii.pill,
    backgroundColor: Colors.light.surfaceMuted,
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
  },
  listTitleRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "baseline",
    justifyContent: "space-between",
    gap: 8,
  },
  listRowTitle: {
    ...Typography.listTitle,
    flexShrink: 1,
  },
  listTitleStacked: {
    flexDirection: "column",
    alignItems: "flex-start",
    gap: 2,
  },
  listMeta: {
    ...Typography.supporting,
    fontFamily: InterFamilies.medium,
    fontVariant: ["tabular-nums"],
    flexShrink: 1,
    maxWidth: "100%",
  },
  listFooter: {
    marginTop: 8,
  },
  keyValue: {
    flexDirection: "row",
    alignItems: "baseline",
    justifyContent: "space-between",
    gap: 16,
    paddingVertical: 12,
  },
  keyValueNode: {
    alignItems: "center",
  },
  keyValueStacked: {
    flexDirection: "column",
    alignItems: "stretch",
    gap: 4,
  },
  keyValueText: {
    ...Typography.listTitle,
    textAlign: "right",
    flexShrink: 1,
    fontVariant: ["tabular-nums"],
  },
  keyValueTextStacked: {
    textAlign: "left",
  },
  sectionTitle: { flexShrink: 1 },
  sectionHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 12,
    minHeight: 32,
  },
  sectionAction: {
    minHeight: ControlSize.minimumTarget,
    paddingVertical: 14,
    paddingHorizontal: 12,
    marginVertical: -8,
    marginHorizontal: -12,
    borderRadius: Radii.control,
  },
  sectionActionLabel: {
    ...Typography.button,
    color: Colors.light.ink,
  },
  stat: {
    padding: 16,
    backgroundColor: Colors.light.surface,
    borderWidth: 1,
    borderColor: Colors.light.border,
    borderRadius: Radii.card,
  },
  statHeader: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 8,
  },
  statLabel: {
    ...Typography.label,
    color: Colors.light.textSecondary,
    flex: 1,
  },
  statValueRow: {
    marginTop: 8,
    flexDirection: "row",
    alignItems: "baseline",
    gap: 4,
  },
  statSection: {
    marginTop: 8,
  },
  statCaptionNext: {
    marginTop: Spacing.half,
  },
  progressTrack: {
    height: 8,
    borderRadius: Radii.pill,
    backgroundColor: Colors.light.progressTrack,
    overflow: "hidden",
  },
  progressFill: {
    height: 8,
    borderRadius: Radii.pill,
    backgroundColor: Colors.light.ink,
  },
  progressTrackDark: {
    backgroundColor: "rgba(250,250,250,0.16)",
  },
  progressFillDark: {
    backgroundColor: Colors.light.onInk,
  },
  skeleton: {
    backgroundColor: Colors.light.surfaceMuted,
    borderRadius: Radii.control,
  },
  sheetScrim: {
    flex: 1,
    justifyContent: "flex-end",
  },
  sheet: {
    flexShrink: 1,
    alignSelf: "center",
    width: "100%",
    maxWidth: MaxContentWidth,
    backgroundColor: Colors.light.surface,
    borderTopLeftRadius: Radii.bottomSheetTop,
    borderTopRightRadius: Radii.bottomSheetTop,
  },
  sheetHandleArea: {
    height: 32,
    alignItems: "center",
    justifyContent: "center",
  },
  sheetHandle: {
    width: 36,
    height: 4,
    borderRadius: Radii.pill,
    backgroundColor: Colors.light.controlBorder,
  },
  sheetHeader: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 24,
  },
  sheetTitle: {
    ...Typography.title,
    flex: 1,
  },
  // Lets the body shrink and scroll once the sheet reaches its max height.
  sheetScroll: {
    flexShrink: 1,
  },
  sheetBody: {
    paddingHorizontal: 24,
    paddingTop: 8,
    gap: 12,
  },
  sheetFooter: {
    paddingHorizontal: 24,
    paddingTop: 12,
    borderTopWidth: 1,
    borderTopColor: Colors.light.border,
    gap: 8,
  },
  statusIcon: {
    width: ControlSize.compact,
    height: ControlSize.compact,
    alignItems: "center",
    justifyContent: "center",
  },
  statusLabel: {
    alignSelf: "flex-start",
    maxWidth: "100%",
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    minHeight: ControlSize.pill,
    paddingVertical: 6,
    paddingLeft: Spacing.two,
    paddingRight: 10,
    borderRadius: Radii.pill,
    backgroundColor: Colors.light.surfaceMuted,
  },
  statusText: {
    ...Typography.pill,
    flexShrink: 1,
  },
  field: {
    width: "100%",
    gap: Spacing.two,
  },
  fieldLabel: {
    ...Typography.label,
  },
  fieldLabelDisabled: {
    color: Colors.light.textTertiary,
  },
  inputBox: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.two,
    minHeight: ControlSize.minimumTarget,
    paddingHorizontal: 15,
    backgroundColor: Colors.light.surface,
    borderColor: Colors.light.controlBorder,
    borderWidth: 1,
    borderRadius: Radii.control,
  },
  // 2 px border, so 1 px less padding keeps the text where it was.
  inputBoxStrong: {
    borderColor: Colors.light.ink,
    borderWidth: 2,
    paddingHorizontal: 14,
  },
  inputBoxDisabled: {
    backgroundColor: Colors.light.surfaceMuted,
    borderColor: Colors.light.border,
  },
  input: {
    flex: 1,
    minWidth: 0,
    minHeight: 44,
    padding: 0,
    ...Typography.body,
  },
  inputDisabled: {
    color: Colors.light.textSecondary,
  },
  inputSuffix: {
    ...Typography.body,
    color: Colors.light.textSecondary,
  },
  fieldHint: {
    ...Typography.supporting,
  },
  fieldHintDisabled: {
    color: Colors.light.textTertiary,
  },
  fieldError: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 6,
  },
  // Centres the 16 px icon on the 20 px first line of the message.
  fieldErrorIcon: {
    marginTop: Spacing.half,
  },
  fieldErrorText: {
    fontFamily: InterFamilies.semibold,
    fontSize: 14,
    lineHeight: 20,
    color: Colors.light.ink,
    flex: 1,
  },
});
