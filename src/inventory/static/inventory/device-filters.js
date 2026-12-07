const building = document.getElementById("id_building");
const room = document.getElementById("id_room");

function updateRooms() {
  for (const option of room.options) {
    const outsideBuilding = Boolean(
      option.value && building.value && option.dataset.building !== building.value
    );
    option.hidden = outsideBuilding;
    option.disabled = outsideBuilding;
  }
  if (room.selectedOptions[0]?.disabled) {
    room.value = "";
  }
}

building.addEventListener("change", updateRooms);
updateRooms();
