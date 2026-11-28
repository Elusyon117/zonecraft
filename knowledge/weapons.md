# Weapons: new guns and weapon animations

Sources: GSC's "Zone Kit Guide: Adding new Weapon" and "Zone Kit — Weapon Animation modding"
(`zonekit-guides.md`). Each step gives GSC's way and, where zonecraft knows one, a better way. Offer both to the
tester when it matters, recommend the better one, and say what the GSC way costs (usually: conflicts with other mods).

## The prototype chain of a weapon
| File (under `GameLite/GameData/`) | What it holds | Link to the next |
|---|---|---|
| `ItemPrototypes/WeaponPrototypes.cfg` | the inventory item (e.g. `GunUDP_HG`) | `GeneralWeaponSetup`, `PlayerWeaponAttributes` |
| `WeaponData/WeaponGeneralSetupPrototypes.cfg` | meshes and parts (`WeaponsStaticMeshParts`), sockets, reload arrays, recoil / dispersion | |
| `WeaponData/.../PlayerWeaponAttributesPrototypes.cfg` | player-side attributes | `DefaultWeaponSettingsSID` |
| `WeaponData/CharacterWeaponSettingsPrototypes/PlayerWeaponSettingsPrototypes.cfg` | `BaseDamage`, `ArmorPiercing`, ... | |
| `ItemGeneratorPrototypes.cfg` | who gets it (e.g. `E01_MQ01_PlayerItemGenerator`, the starting kit) | item SIDs |

Grep the kit's copies for the exact paths before writing (`zonekit.md`); NPC and player settings are split.

## New weapon
1. Create the mod. Mirror a vanilla weapon's asset folder layout under the mod (Content Browser → Show in Explorer,
   copy the folder, delete the copied assets) and import or copy your meshes, materials and textures into it.
2. Write the prototypes (copy the closest vanilla struct, the guide uses the UDP pistol, give it a new name and
   `SID` such as `GunNewWeapon_HG`, point its links at your other new SIDs):
   - **GSC's way**: copy the whole vanilla files (`WeaponPrototypes.cfg`, `WeaponGeneralSetupPrototypes.cfg`,
     `ItemGeneratorPrototypes.cfg`, ...) into the mod at the same paths and append your structs. Simple, but each
     copied file replaces the game's file and every other mod's patches to it, and goes stale on the next game patch.
   - **Better way (recommended)**: only your new structs, in a **plain `.cfg` with a unique name inside the folder
     named after each prototype file**, e.g. `Mods\<Mod>\Content\GameLite\GameData\ItemPrototypes\WeaponPrototypes\<Mod>.cfg`,
     `...\WeaponData\WeaponGeneralSetupPrototypes\<Mod>.cfg` (`config-files.md` § Patch files). Inherit
     (`{refkey=GunUDP_HG}`) and list only what differs: shorter, and later game fixes to the base gun reach yours.
3. `WeaponsStaticMeshParts` and other asset fields take references: right-click the asset → **Copy Reference** and
   paste.
4. Set the numbers in your player weapon settings struct (`BaseDamage`, `ArmorPiercing`).
5. Make it obtainable:
   - **GSC's way**: edit the starting kit `E01_MQ01_PlayerItemGenerator` (swap `Gun_SkifGun_HG` for your SID). As a
     `{bpatch}` patch, not a copied file. It only reaches **new games**.
   - **Other options**: a `{bpatch}` on a trader's or a stash's item generator (existing saves see it once the trader
     restocks or the stash is opened); or a quest `Item Add` node started from your ModWorldSubsystem
     (`quests.md`), which hands it out in existing saves too. Magazine meshes are item-generator entries as well.
6. Recoil (optional):
   - **GSC's way**: check out `CameraPatternBlendCurve_Pistols` (or the curve your class uses) and edit it. An
     asset override: it changes every pistol, and conflicts with any mod that touches the same curve.
   - **Better way**: if the change is per gun, `{bpatch}` the recoil / dispersion fields of your weapon's struct in
     `WeaponGeneralSetupPrototypes` (grep the vanilla struct for them; grEdit Ballistics works this way,
     `compatibility.md`). Override the curve only when the curve's shape itself must change.
7. Package and test. See "Testing" in `pipeline.md` § 5: a local test pak is faster than GSC's upload-and-subscribe.

## Changing a weapon animation
1. Prepare the new animation in a DCC tool (GSC recommends Maya) on the game's skeleton.
2. Choose how it gets in:
   - **GSC's way (replace)**: there are two sets, the **player's arms** animation/montage and the **weapon's own**
     animation; replace both. Select each asset in the Content Browser, reimport it from your file (this checks it
     out into the mod), and set the **Animation Montage** length to the new length. Names must stay the vanilla
     ones. Simple, and right for "this reload looks different". The cost: each replaced asset is an override, so
     two mods replacing the same animation conflict (last-mounted wins), and game patches can make it stale.
   - **Better way when you add rather than replace** (a new action, gesture or pose): keep the animation as new
     content under `/<Mod>/` and play it from your own runtime host (ModWorldSubsystem + actor,
     `runtime-host.md`) as a montage, in the mod's own slot group so it does not fight the game's montages
     (`animation.md` § Safe ways). No vanilla asset is touched, so it cannot conflict.
3. If the timing changed, patch the matching cfg timing (e.g. a jam animation going from 3.5 s to 5 s) with a
   `{bpatch}` patch. GSC's guide copies the whole cfg file; a patch does the same without replacing other mods' edits.
4. Package and test. Bigger player animation work (montage layers, AnimBP overrides and their crash families):
   `animation.md`.

## Custom-model weapons (verified in custom rifle, SMG and revolver mods, 2026-10/11)
**Meshes and materials**
- `WeaponsStaticMeshParts` meshes are joint-local (pivot on the joint, in `jnt_offset` axes: X forward, Z up). Read
  joint poses and part motion from the vanilla weapon before deciding which part goes on which joint.
- Material parent `MI_PBR_Weapons`. A material without that parent chain lacks the first-person foreground FOV offset
  and is drawn away from the hands; on a child, `ForegroundFOVEnabled = 1` turns it on.
- **Give each part mesh one material.** Meshes with several slots showed retail-only blocky / streaked patches and the
  wrong atlas on some surfaces (the editor looked fine); cfg `Materials` variants changed nothing. Splitting into
  single-material meshes fixed it. On one gun with a merged frame, a copy of the affected part pushed 0.1 cm along its
  normals, added as a separate part, hid the patches (cause unknown).
- Cut and move geometry offline and import through the normal FBX importer:
  `StaticMesh.build_from_static_mesh_descriptions` drops normals and tangents.
- `MeshPrototypes` has `ScaleX/Y/Z` but no position offset, and scaling did not hide a grip mesh (use a blank mesh).
  `CompatibleAttachments` takes a socket, a per-weapon `MeshPrototypeSID` and rotation / scale, no offset: placement
  comes from the weapon socket or from the attachment mesh's own pivot / sockets.

**Sockets**
- Skeleton sockets are shared with vanilla. `rename_socket` / editing a socket on a copied weapon skeletal mesh edits
  the vanilla skeleton in memory and is lost on editor restart; `find_socket` also returns skeleton sockets, so require
  `socket.get_outer()` to be your mesh. Mesh-only sockets are made by hand (Customize / Create Mesh Socket); Python
  cannot name them. Otherwise attach to an existing socket and put the offset in the attachment mesh's own socket.
- A mesh socket named like a bone (e.g. `jnt_clip_base`; customize a donor socket, rename it and drag it onto the
  bone) wins over the bone in name lookups: it moves every magazine and keeps the reload animation.

**Baked features through hidden preinstalled items** (`PreinstalledAttachmentsItemPrototypeSIDs` with
`bHiddenInInventory = true`, plus a `CompatibleAttachments` entry; item `bPermanent`; give them no
`WeaponSpecificIcon` or the technician screen draws them)
- Suppressor: item from `ARSilencerTemplate`, invisible mesh with socket `SilencerMuzzle` at the suppressor tip.
- Foregrip pose: item from `GripTemplate` with a blank / speck mesh. The hand position is fixed by the animation, so
  move the modelled grip to the hand.
- Laser: the beam starts at socket `LaserSocket` on the laser attachment's mesh, so a modelled laser gives no beam by
  itself. Use a `LaserTemplate` / `LaserHPTemplate` item whose blank mesh has `LaserSocket` at the lens; own colours =
  Niagara copies edited by hand (`LaserSight.VFXPath` / `PlayerVFXPath`).
- Real weapon-mounted light (`EAttachType::WeaponFlashlight`): dead end, no light in PIE with either flashlight key.

**Magazines and attachments that freeze the gun**
- Reload montages are keyed by magazine item SID: `PlayerFirearmAnimCollection.internal_animations.reloading`. A
  compatible magazine (or a new magazine SID) with no key freezes the gun; add the key (editable in Python) in your
  collection copy.
- Fitting a sight in hand needs `internal_animations.attaching_by_sid[<sight SID>]`; a missing entry freezes the gun.
  The attach montage's `AnimNotify_AttachItem.binded_attach_sid` picks the model shown in the hand: one montage per
  sight (`unreal.AnimationLibrary.get_animation_notify_events`).
- Capacity comes from the magazine attachment's `MaxAmmo`, not the weapon's.

**Aiming**
- Keep sight sockets at the height the sight's aim data expects; lowering them leaves the ADS camera where it was.
  Move the gun geometry instead (all own parts, magazines, sockets). Judge third-party sight alignment in retail.
- A weapon AnimBP bone shift to move the ADS view is dropped after the last shot of a magazine (and on one revolver had
  no effect in retail though it worked in PIE). Do not ship it. A mesh-only `AimSocket` override had no visible effect
  in PIE on two guns.
- Templates can carry an ADS zoom (`AimingFOVModifier` / `OffsetAimingFOVModifier`; 1.0 = none).

**Dropped model and icon**
- World mesh in the `jnt_offset` frame, no magazine baked in, with every socket the compatible list uses (missing ones
  put attachments at the mesh origin; hidden preinstalls still render). Set `MeshInWorldPrototypeSID`; if that line is
  lost the template's default (an AK) drops. Merge with `StaticMeshEditorSubsystem.merge_static_mesh_actors`.
- Icon: 648x258, muzzle left, framed like the body art the attachment overlay icons were drawn for. A high-res
  screenshot of the world mesh in the Static Mesh editor (Left ortho, Lit, manual EV100 about -3.2), cut out, looked
  better than SceneCapture renders (those need `show_only_actor_components`; base-colour capture loses black parts).
