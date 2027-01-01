/** The parts of a NetworkDevice and a NetworkPerson (services/network.ts) that place it on the map. */
interface Placed {
  id: number
  hardware: string | null
  through: string | null
  kind: string
  here: boolean
  is_router: boolean
  whose: { kind: string; id: number } | null
}
interface Person {
  kind: string
  id: number
  name: string | null
}

export interface MapGroup<Device> {
  id: string
  title: string
  devices: Device[]
}

export interface MapBranch<Device> {
  id: string
  /** The hardware address of the extender in between. Null: none that we can see. */
  through: string | null
  extender?: Device
  groups: MapGroup<Device>[]
}

/** The devices that are here now: what each is connected through, then by type or person. */
export function networkMap<Device extends Placed>(
  devices: Device[], people: Person[], by: 'type' | 'person', kinds: Record<string, { label: string }>,
): { router: Device | undefined; branches: MapBranch<Device>[] } {
  const here = devices.filter((device) => device.here)
  const router = here.find((device) => device.is_router)
  // An extender can sleep through a scan that still sees what's behind it, so look it up among all of them.
  const extenderAt = (address: string) => devices.find((device) => device.hardware === address)
  const through = [...new Set(here.map((device) => device.through).filter((address) => address !== null))]
    // What's "behind" the router itself is simply connected to it.
    .filter((address) => address !== router?.hardware)
  const heads = new Set(through.map((address) => extenderAt(address)?.id))

  const grouped = (found: Device[]): MapGroup<Device>[] => {
    const all = by === 'type'
      ? Object.entries(kinds).map(([kind, { label }]) => ({
        id: kind, title: label, devices: found.filter((device) => (device.kind in kinds ? device.kind : 'unknown') === kind),
      }))
      : [
        ...people.map((person) => ({
          id: `${person.kind}-${person.id}`, title: person.name ?? 'A name that can’t be read',
          devices: found.filter((device) => device.whose?.kind === person.kind && device.whose.id === person.id),
        })),
        {
          id: 'nobody', title: 'Nobody in particular',
          devices: found.filter((device) => !people.some((person) => device.whose?.kind === person.kind && device.whose.id === person.id)),
        },
      ]
    return all.filter((group) => group.devices.length)
  }

  const branches = [
    ...through.map((address) => ({
      id: address, through: address, extender: extenderAt(address),
      groups: grouped(here.filter((device) => device.through === address && !device.is_router)),
    })),
    {
      id: 'direct', through: null,
      groups: grouped(here.filter((device) =>
        !device.is_router && !heads.has(device.id) && (device.through === null || !through.includes(device.through)))),
    },
  ].filter((branch) => branch.groups.length)
  return { router, branches }
}
