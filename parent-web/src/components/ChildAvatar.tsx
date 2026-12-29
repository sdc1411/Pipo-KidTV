import { useEffect, useState } from "react";

interface ChildAvatarProps {
  emoji: string;
  avatarUrl?: string | null;
  bg?: string;
  size?: number;
  radius?: number;
  alt?: string;
}

export function ChildAvatar({
  emoji,
  avatarUrl,
  bg = "#FCE7F3",
  size = 44,
  radius = 14,
  alt = "Avatar bé",
}: ChildAvatarProps) {
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => {
    setImgFailed(false);
  }, [avatarUrl]);

  const showImg = Boolean(avatarUrl) && !imgFailed;

  return (
    <div
      style={{
        width: size,
        height: size,
        borderRadius: radius,
        background: bg,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        fontSize: Math.round(size * 0.52),
        overflow: "hidden",
        flexShrink: 0,
      }}
    >
      {showImg ? (
        <img
          src={avatarUrl!}
          alt={alt}
          style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
          onError={() => setImgFailed(true)}
        />
      ) : (
        <span>{emoji || "🧒"}</span>
      )}
    </div>
  );
}
